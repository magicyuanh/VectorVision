"""视觉理解 Adapter（M2 实现，docs/06 §3.3 / docs/10 §1.2~1.4 D-M4/D-M5/D-M10）。

薄封装两个 HTTP 调用（MinerU :8000、Ollama :11434），不重复实现双路融合逻辑。

**职责分工（D-M5）**：
- MinerU = 文字/版面/表格 OCR 结构化（`extract_annotations` → list[TextSpan]，source=vision_ocr）；
- qwen3-vl = 图像级语义理解（`understand` → Answer：图类型/装配关系/标注意图/标题栏）。

**MinerU 契约（D-M4，已实测 openapi）**：
- 默认 `POST {mineru.endpoint}/parse`，JSON body 传服务端 pdf_path（同机免上传）；
- `mineru.use_upload=true` 时走 `POST /parse_upload`（multipart）；
- 实测响应：`{status, output_dir, md_path, files, markdown}`；`files` 含 `*_content_list.json`
  结构化块列表 `[{type, text?, bbox?, page_idx}]`（docs/10 §1.2 预期 md_content/blocks 与实测
  有出入，M2 按实测归一为 ParseResult）。

**Ollama 契约（已实测 /api/tags 含 qwen3-vl:30b）**：
- `POST {ollama.endpoint}/api/generate`，body `{"model","prompt","images":[base64],"stream":false}`；
- `retry_max=2` 指数退避 1s/2s；`timeout_sec=300`；响应 `{"response","total_duration"}`。

**异常纪律（docs/10 §7 第 5 条）**：Adapter 只抛 `VisionUnavailableError`（不可用/超时/模型缺失，
message 含服务地址与启动指引）；Service 捕获转降级标记。
"""

from __future__ import annotations

import base64
import io
import json
import re
import time
from pathlib import Path
from typing import Any

import httpx

from vv.config import VisionConfig
from vv.exceptions import VisionUnavailableError
from vv.models.vision import Answer, BBox, HealthStatus, ParseResult, TextSpan

# PNG 超过此字节数则缩放后再 base64（30B 显存友好，docs/10 §1.3）。
_MAX_IMAGE_BYTES = 8 * 1024 * 1024
# 健康检查短超时（秒）：探活不应长时间阻塞（配置超时用于业务调用）。
_HEALTH_TIMEOUT_SEC = 10.0
# 标题栏 JSON 片段正则（尽力解析 `{...}`）。
_JSON_FRAGMENT_RE = re.compile(r"\{[^{}]*\}")


class VisionAdapter:
    """MinerU + Ollama(Qwen3-VL) 薄封装。"""

    def __init__(self, config: VisionConfig | None = None) -> None:
        """初始化。config 为 VisionConfig（docs/10 §3.2）。"""
        self.config = config if config is not None else VisionConfig()
        # _call_ollama 返回文本（类图契约 str）；latency 经实例字段回传（P0 串行安全）。
        self._last_latency_ms: int = 0

    # ---------- 公开方法 ----------

    def check_health(self) -> HealthStatus:
        """探测 MinerU/Ollama 可达性与模型存在性 → HealthStatus（不抛异常）。"""
        mineru_ok = self._check_mineru()
        ollama_ok, model_ok = self._check_ollama()
        status = HealthStatus(
            ok=mineru_ok and ollama_ok and model_ok,
            mineru_ok=mineru_ok,
            ollama_ok=ollama_ok,
            model_ok=model_ok,
        )
        if not status.ok:
            status.detail = self._health_detail(mineru_ok, ollama_ok, model_ok)
        return status

    def understand(self, png_path: Path, pdf_path: Path, question: str) -> Answer:
        """图像级语义理解：PNG 喂 qwen3-vl → Answer。

        D-M10 签名（渲染移出后显式双产物）：png_path 供 Ollama 视觉推理；pdf_path 为
        契约保留（MinerU 子路走 extract_annotations；本方法不重复调用 MinerU）。
        服务不可用抛 VisionUnavailableError（重试 retry_max 次后）。
        """
        png_path = Path(png_path)
        pdf_path = Path(pdf_path)
        if not png_path.is_file():
            raise VisionUnavailableError(f"语义理解输入 PNG 不存在：{png_path}")
        if not pdf_path.is_file():
            raise VisionUnavailableError(f"语义理解输入 PDF 不存在：{pdf_path}")

        prompt = question or self.config.ollama.prompt_template
        text = self._call_ollama([png_path], prompt)
        return Answer(
            question=prompt,
            text=text,
            title_block=self._parse_title_block(text),
            model=self.config.ollama.model,
            latency_ms=self._last_latency_ms,
        )

    def extract_annotations(self, pdf_path: Path) -> list[TextSpan]:
        """标注文字 OCR（双源之一）→ list[TextSpan]（source=vision_ocr）。

        服务不可用抛 VisionUnavailableError；规整失败（content_list 缺失）时
        降级用 markdown 文本行兜底，annotations 不因此为空。
        """
        pdf_path = Path(pdf_path)
        if not pdf_path.is_file():
            raise VisionUnavailableError(f"OCR 输入 PDF 不存在：{pdf_path}")
        result = self._call_mineru(pdf_path)
        if not result.ok:
            raise VisionUnavailableError(result.error or "MinerU 解析失败")

        blocks = self._blocks_to_text_spans(result.blocks)
        if blocks:
            return blocks
        # content_list 无文本块（如纯图 PDF）→ markdown 行兜底，避免 annotations 空。
        return self._markdown_to_text_spans(result.md_content)

    # ---------- 内部：HTTP 调用 ----------

    def _call_mineru(self, pdf_path: Path) -> ParseResult:
        """内部：MinerU 解析 PDF → ParseResult（HTTP + 状态码检查 + 原始 JSON 返回）。

        响应规整（content_list 读取 / markdown 提取）在本方法内完成——Adapter 只返回
        pydantic 对象（docs/10 §1.2 铁律）。
        """
        mineru = self.config.mineru
        url = f"{mineru.endpoint}{mineru.parse_upload_path if mineru.use_upload else mineru.parse_path}"
        try:
            if mineru.use_upload:
                with open(pdf_path, "rb") as fh:
                    files = {"file": (pdf_path.name, fh, "application/pdf")}
                    data = {
                        "backend": mineru.backend,
                        "lang": mineru.lang,
                    }
                    resp = httpx.post(url, files=files, data=data, timeout=mineru.timeout_sec)
            else:
                payload = {
                    "pdf_path": str(pdf_path),
                    "backend": mineru.backend,
                    "lang": mineru.lang,
                }
                resp = httpx.post(url, json=payload, timeout=mineru.timeout_sec)
        except httpx.HTTPError as exc:
            raise VisionUnavailableError(
                f"MinerU 不可达：{url}（{exc}）。请确认 MinerU 服务已启动"
                "（nssm MinerUService，http://127.0.0.1:8000/health）。"
            ) from exc

        if resp.status_code < 200 or resp.status_code >= 300:
            raise VisionUnavailableError(
                f"MinerU 解析失败：{url} 返回 HTTP {resp.status_code}"
                f"（{resp.text[:200]}）。"
            )
        try:
            raw: dict[str, Any] = resp.json()
        except ValueError as exc:
            raise VisionUnavailableError(f"MinerU 响应非 JSON：{url}（{resp.text[:200]}）") from exc

        return self._normalize_parse_result(raw, pdf_path)

    def _call_ollama(self, images: list[Path], prompt: str) -> str:
        """内部：Ollama /api/generate 视觉推理 → 模型回复文本。

        超时/非 2xx → 按 retry_max 指数退避（1s/2s）重试；耗尽后抛 VisionUnavailableError
        （message 含端点与 `ollama pull qwen3-vl:30b` 指引）。
        """
        ollama = self.config.ollama
        url = f"{ollama.endpoint}/api/generate"
        images_b64 = [self._encode_image(Path(p)) for p in images]

        attempt = 0
        last_err: str | None = None
        while True:
            try:
                payload = {
                    "model": ollama.model,
                    "prompt": prompt,
                    "images": images_b64,
                    "stream": False,
                }
                resp = httpx.post(url, json=payload, timeout=ollama.timeout_sec)
                if resp.status_code < 200 or resp.status_code >= 300:
                    last_err = f"HTTP {resp.status_code}（{resp.text[:200]}）"
                else:
                    data = resp.json()
                    self._last_latency_ms = self._duration_ns_to_ms(data.get("total_duration"))
                    return str(data.get("response", ""))
            except (httpx.HTTPError, ValueError) as exc:
                last_err = str(exc)

            attempt += 1
            if attempt > ollama.retry_max:
                break
            time.sleep(min(2 ** attempt, 2))  # 指数退避：1s/2s（retry_max=2）

        raise VisionUnavailableError(
            f"Ollama 推理失败：{url}（模型 {ollama.model}；{last_err or '未知错误'}）。"
            "请确认 Ollama 已启动（http://127.0.0.1:11434）且模型已拉取："
            "ollama pull qwen3-vl:30b。"
        )

    # ---------- 内部：规整/辅助 ----------

    def _check_mineru(self) -> bool:
        """GET {mineru.endpoint}{mineru.health_path} → 2xx 即健康（不抛）。"""
        mineru = self.config.mineru
        url = f"{mineru.endpoint}{mineru.health_path}"
        try:
            resp = httpx.get(url, timeout=_HEALTH_TIMEOUT_SEC)
            return 200 <= resp.status_code < 300
        except httpx.HTTPError:
            return False

    def _check_ollama(self) -> tuple[bool, bool]:
        """GET {ollama.endpoint}/api/tags → (可达, 模型存在)。不抛异常。"""
        ollama = self.config.ollama
        url = f"{ollama.endpoint}/api/tags"
        try:
            resp = httpx.get(url, timeout=_HEALTH_TIMEOUT_SEC)
            if resp.status_code < 200 or resp.status_code >= 300:
                return False, False
            data = resp.json()
            models = [m.get("name", "") for m in data.get("models", [])]
            return True, ollama.model in models
        except (httpx.HTTPError, ValueError):
            return False, False

    def _health_detail(self, mineru_ok: bool, ollama_ok: bool, model_ok: bool) -> str:
        """组装健康检查失败摘要（含端点地址与启动指引）。"""
        parts: list[str] = []
        if not mineru_ok:
            parts.append(
                f"MinerU 不可达（{self.config.mineru.endpoint}{self.config.mineru.health_path}），"
                "请启动 nssm MinerUService"
            )
        if not ollama_ok:
            parts.append(f"Ollama 不可达（{self.config.ollama.endpoint}/api/tags）")
        if ollama_ok and not model_ok:
            parts.append(f"模型缺失 {self.config.ollama.model}，请运行 ollama pull qwen3-vl:30b")
        return "；".join(parts) if parts else "视觉服务状态未知"

    @staticmethod
    def _normalize_parse_result(raw: dict[str, Any], pdf_path: Path) -> ParseResult:
        """把 MinerU /parse 原始响应规整为 ParseResult（实测响应结构，docs/10 §1.2）。"""
        md_content = str(raw.get("markdown", ""))
        blocks: list[dict[str, Any]] = []
        page_count = 1
        files = raw.get("files", [])
        if isinstance(files, list):
            content_list = VisionAdapter._find_content_list(files)
            if content_list is not None:
                try:
                    parsed = json.loads(content_list.read_text(encoding="utf-8"))
                    if isinstance(parsed, list):
                        blocks = [b for b in parsed if isinstance(b, dict)]
                except (OSError, ValueError):
                    blocks = []
            for block in blocks:
                page_idx = block.get("page_idx")
                if isinstance(page_idx, int):
                    page_count = max(page_count, page_idx + 1)
        status_ok = str(raw.get("status", "ok")) == "ok"
        return ParseResult(
            md_content=md_content,
            blocks=blocks,
            page_count=page_count,
            raw=raw,
            ok=status_ok,
            error=None if status_ok else f"status={raw.get('status')!r}",
        )

    @staticmethod
    def _find_content_list(files: list[Any]) -> Path | None:
        """从 MinerU files 列表找 `*_content_list.json`（结构化块来源）。"""
        for f in files:
            path = Path(str(f))
            if path.name.endswith("_content_list.json") and path.is_file():
                return path
        return None

    @staticmethod
    def _blocks_to_text_spans(blocks: list[dict[str, Any]]) -> list[TextSpan]:
        """结构化块 → list[TextSpan]（text 块；bbox 转 BBox；page 1-based）。"""
        spans: list[TextSpan] = []
        for block in blocks:
            if block.get("type") != "text":
                continue
            text = str(block.get("text", "")).strip()
            if not text:
                continue
            page = int(block.get("page_idx", 0)) + 1 if isinstance(block.get("page_idx"), int) else 1
            bbox = VisionAdapter._bbox_from_list(block.get("bbox"))
            spans.append(TextSpan(text=text, page=page, bbox=bbox, confidence=None, source="vision_ocr"))
        return spans

    @staticmethod
    def _bbox_from_list(value: Any) -> BBox | None:
        """MinerU bbox [x0, y0, x1, y1] → BBox(x, y, w, h)。非法值返回 None。"""
        if not isinstance(value, (list, tuple)) or len(value) < 4:
            return None
        try:
            x0, y0, x1, y1 = (float(v) for v in value[:4])
        except (TypeError, ValueError):
            return None
        return BBox(x=x0, y=y0, w=max(0.0, x1 - x0), h=max(0.0, y1 - y0))

    @staticmethod
    def _markdown_to_text_spans(md_content: str) -> list[TextSpan]:
        """markdown 全文兜底 → 按非空行拆 TextSpan（content_list 无文本块时）。"""
        spans: list[TextSpan] = []
        for line in md_content.splitlines():
            text = line.strip().lstrip("#").strip()
            if not text:
                continue
            spans.append(TextSpan(text=text, page=1, bbox=None, confidence=None, source="vision_ocr"))
        return spans

    @staticmethod
    def _parse_title_block(text: str) -> dict[str, str]:
        """从模型回答中尽力解析标题栏 JSON（`{...}` 片段 → dict）。失败返回空 dict 不抛。"""
        for match in _JSON_FRAGMENT_RE.findall(text):
            try:
                data = json.loads(match)
                if isinstance(data, dict):
                    return {str(k): str(v) for k, v in data.items()}
            except (ValueError, TypeError):
                continue
        return {}

    @staticmethod
    def _duration_ns_to_ms(value: Any) -> int:
        """Ollama total_duration（ns）→ ms。非数值返回 0。"""
        try:
            return int(float(value) / 1_000_000)
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def _encode_image(path: Path, max_bytes: int = _MAX_IMAGE_BYTES) -> str:
        """PNG → base64；超过 max_bytes 时缩放后再编码（30B 显存友好，docs/10 §1.3）。

        缩放依赖 Pillow（matplotlib 的传递依赖，核心已声明）；Pillow 不可用时
        回退原始 base64（不抛）。
        """
        data = path.read_bytes()
        if len(data) <= max_bytes:
            return base64.b64encode(data).decode("ascii")
        try:
            from PIL import Image

            img: Any = Image.open(io.BytesIO(data))
            for _ in range(6):  # 最多 6 次减半（128x 上限内收敛）
                img = img.resize((img.width // 2, img.height // 2))
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                if buf.tell() <= max_bytes:
                    return base64.b64encode(buf.getvalue()).decode("ascii")
                data = buf.getvalue()
            return base64.b64encode(data).decode("ascii")
        except Exception:
            return base64.b64encode(path.read_bytes()).decode("ascii")
