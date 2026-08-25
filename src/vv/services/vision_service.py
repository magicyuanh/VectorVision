"""VisionService：视觉路编排（M2 实现，docs/06 §4.1 / docs/10 §1.5 / §4 D-M9）。

analyze() 编排：确保 DXF（DWG 输入复用 ODA 转换，与 VectorService 对称）→
RenderAdapter 渲染（PNG+PDF 双产物）→ VisionAdapter 双子路独立调用独立降级
（MinerU OCR + qwen3-vl 语义）→ VisionReport。

**降级语义（docs/10 §1.5 判定矩阵）**：
- 仅 MinerU 挂 → degraded=True + reason=mineru_unavailable；answer 仍产出；annotations=[]
- 仅 Ollama 挂 → degraded=True + reason=ollama_unavailable；annotations 仍产出；answer 缺省
- 渲染失败 → degraded=True + reason=render_failed（空报告）
- ODA 转换失败（DWG 输入）→ degraded=True + reason=dxf_convert_failed（空报告）
- 双挂 → degraded=True + reason=vision_service_unavailable（空报告）
- ODA 不可用且无 dxf_path → 抛 OdaNotInstalledError（致命，同 VectorService）

Service 层捕获 Adapter 异常转降级标记，**不抛**（docs/10 §7 第 5 条）；
仅 ODA 不可用且无 dxf 来源时致命（同 VectorService 行为）。
"""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from typing import Any

from vv.config import ServiceConfig, VisionConfig
from vv.exceptions import ConversionError, OdaNotInstalledError, VisionUnavailableError
from vv.models.report import VisionReport
from vv.models.vision import Answer

# 降级 reason 全集（docs/10 §7 第 4 条）。
_REASON_DXF_CONVERT_FAILED = "dxf_convert_failed"
_REASON_RENDER_FAILED = "render_failed"
_REASON_MINERU_UNAVAILABLE = "mineru_unavailable"
_REASON_OLLAMA_UNAVAILABLE = "ollama_unavailable"
_REASON_VISION_SERVICE_UNAVAILABLE = "vision_service_unavailable"

# summary JSON 感知字段候选（C-3 修复，docs/11 D-M23）：模型 JSON 回答的标题栏键。
_SUMMARY_JSON_FIELDS = ("title", "drawingType", "图名", "标题", "材料", "图号", "drawing_type")


class VisionService:
    """视觉理解编排（路径 A）。"""

    def __init__(
        self,
        oda: Any,
        render: Any,
        vision: Any,
        config: ServiceConfig | None = None,
        vision_config: VisionConfig | None = None,
    ) -> None:
        """oda: OdaConverterAdapter；render: RenderAdapter；vision: VisionAdapter；
        config: ServiceConfig（临时目录等）；vision_config: VisionConfig（默认问题等）。"""
        self.oda = oda
        self.render = render
        self.vision = vision
        self.config = config if config is not None else ServiceConfig()
        self.vision_config = vision_config if vision_config is not None else VisionConfig()

    def analyze(self, dwg_path: Path, *, dxf_path: Path | None = None) -> VisionReport:
        """视觉路编排 → VisionReport（单路失败转降级标记；仅 ODA 不可用且无 dxf 致命）。

        编排顺序（docs/10 §4.1 / UT-SVC-07）：ensure DXF → render → extract_annotations
        → understand。MinerU 与 Ollama 两子路独立调用、独立降级（D-M5）。
        临时目录生命周期：本方法内创建 → 所有退出路径统一清理（finally，R4）。
        """
        dwg_path = Path(dwg_path)
        tmp_dir: Path | None = None
        cleanup_tmp = False
        try:
            if dxf_path is not None:
                # dxf_path 显式传入 → 直通（跳过 ODA）；渲染目录用临时目录（不污染源目录）。
                # 统一走 tmp/run-<uuid>/，生命周期与 ODA 场景一致（finally 清理）。
                tmp_dir = self._make_tmp_dir()
                cleanup_tmp = not self.config.tmp_keep
                source_dxf: Path = Path(dxf_path)
            else:
                # ODA 转换到英文临时目录 tmp/run-<uuid>/（R4）。
                if not self.oda.is_available():
                    raise OdaNotInstalledError()  # 致命：无 dxf 来源且 ODA 不可用
                tmp_dir = self._make_tmp_dir()
                cleanup_tmp = not self.config.tmp_keep
                try:
                    converted = self._convert_to_dxf(dwg_path, tmp_dir)
                except ConversionError as exc:
                    return self._degrade(_REASON_DXF_CONVERT_FAILED, detail=self._detail_from(exc))
                except Exception as exc:
                    return self._degrade(_REASON_DXF_CONVERT_FAILED, detail=str(exc))
                if converted is None:
                    return self._degrade(
                        _REASON_DXF_CONVERT_FAILED,
                        detail="ODA 转换未产出 DXF 产物",
                    )
                source_dxf = converted

            # 渲染（PNG+PDF 双产物，docs/10 §1.1 D-M2）
            try:
                result = self._render(source_dxf, self._render_dir(tmp_dir))
            except Exception as exc:
                return self._degrade(_REASON_RENDER_FAILED, detail=self._detail_from(exc))

            report = VisionReport()

            # MinerU 子路（OCR 结构化）——独立降级
            try:
                report.annotations = self.vision.extract_annotations(result.pdf_path)
            except VisionUnavailableError as exc:
                report = self._degrade(_REASON_MINERU_UNAVAILABLE, detail=str(exc))
                report.annotations = []
            except Exception as exc:
                report = self._degrade(_REASON_MINERU_UNAVAILABLE, detail=f"未知异常：{exc}")
                report.annotations = []

            # Ollama 子路（语义理解）——独立降级
            question = self.vision_config.ollama.prompt_template
            try:
                answer = self.vision.understand(result.png_path, result.pdf_path, question)
            except VisionUnavailableError as exc:
                # 仅改 degraded 标记，保留已产出的 annotations（docs/10 §1.5 矩阵）。
                if report.degraded.degraded:
                    # 双挂 → 取最严重 reason（docs/10 §1.5 矩阵）
                    self._mark_degraded(
                        report,
                        _REASON_VISION_SERVICE_UNAVAILABLE,
                        detail=f"{report.degraded.detail or ''}; Ollama: {exc}",
                    )
                else:
                    self._mark_degraded(report, _REASON_OLLAMA_UNAVAILABLE, detail=str(exc))
                answer = Answer(question=question)
            except Exception as exc:
                self._mark_degraded(report, _REASON_OLLAMA_UNAVAILABLE, detail=f"未知异常：{exc}")
                answer = Answer(question=question)

            report.answer = answer
            report.summary = self._make_summary(answer.text)
            return report
        finally:
            if cleanup_tmp and tmp_dir is not None:
                shutil.rmtree(tmp_dir, ignore_errors=True)

    def _degrade(self, reason: str, *, detail: str | None = None) -> VisionReport:
        """构造降级 VisionReport（docs/05 §4.5 DegradationInfo）。"""
        report = VisionReport()
        self._mark_degraded(report, reason, detail=detail)
        return report

    @staticmethod
    def _mark_degraded(report: VisionReport, reason: str, *, detail: str | None = None) -> None:
        """在既有报告上打降级标记（保留已产出的另一子路数据，docs/10 §1.5）。"""
        report.degraded.degraded = True
        report.degraded.reason = reason
        report.degraded.detail = detail

    def _make_tmp_dir(self) -> Path:
        """创建英文临时目录 tmp/run-<uuid>/（R4：规避中文路径子进程风险）。"""
        base = Path(self.config.expanded_tmp_dir())
        run_dir = base / f"run-{uuid.uuid4().hex}"
        run_dir.mkdir(parents=True, exist_ok=True)
        return run_dir

    @staticmethod
    def _render_dir(tmp_dir: Path | None) -> Path:
        """渲染产物目录：tmp/run-<uuid>/render/（docs/10 §7 第 1 条）。

        tmp_dir 恒非 None（analyze 统一创建 run 目录）；None 兜底用系统临时目录
        （防御性，正常不触发）。
        """
        if tmp_dir is not None:
            render_dir = tmp_dir / "render"
            render_dir.mkdir(parents=True, exist_ok=True)
            return render_dir
        import tempfile

        base = Path(tempfile.mkdtemp(prefix="vv-render-"))
        render_dir = base / "render"
        render_dir.mkdir(parents=True, exist_ok=True)
        return render_dir

    def _render(self, dxf_path: Path, render_dir: Path) -> Any:
        """调 RenderAdapter.render → RenderResult。"""
        return self.render.render(dxf_path, out_dir=render_dir)

    def _convert_to_dxf(self, dwg_path: Path, tmp_dir: Path) -> Path | None:
        """单文件 DWG → 临时目录 → ODA 转 DXF；返回产物路径（无产物返回 None）。

        与 VectorService._convert_to_dxf 同款逻辑（docs/10 §1.6 对齐）。
        """
        input_dir = tmp_dir / "input"
        output_dir = tmp_dir / "output"
        input_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(dwg_path, input_dir / dwg_path.name)
        products = self.oda.convert(
            input_dir=input_dir,
            output_dir=output_dir,
            fmt="dxf",
            version=self._oda_dxf_version(),
            audit=1,
        )
        if not products:
            return None
        return Path(products[0])

    def _oda_dxf_version(self) -> str:
        """读取 ODA 目标 DXF 版本（优先 oda.config.dxf_version，默认 ACAD2018）。"""
        oda_config = getattr(self.oda, "config", None)
        version = getattr(oda_config, "dxf_version", None)
        return str(version) if version else "ACAD2018"

    @staticmethod
    def _detail_from(exc: Exception) -> str:
        """把异常转成摘要字符串（降级 detail 用）。"""
        errors = getattr(exc, "errors", None)
        if isinstance(errors, list) and errors:
            return str(errors)[:500]
        return str(exc)

    @staticmethod
    def _make_summary(answer_text: str, max_chars: int = 200) -> str:
        """summary = answer.text 摘要（≤200 字）。

        M3 改进（docs/11 D-M23/C-3）：JSON 感知——answer.text 含 `{...}` JSON 片段时，
        从 title/drawingType/图名/材料等字段组合摘要，避免纯 JSON 回答退化为 1 字符；
        非 JSON → 保持 M2 首句截断行为；纯 JSON 无可用字段 → 占位文案（非空）。
        """
        if not answer_text:
            return ""
        text = answer_text.strip()

        # JSON 感知：尝试解析 answer.text 中的 `{...}` 片段（C-3）。
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            fragment = text[start : end + 1]
            try:
                import json

                data = json.loads(fragment)
            except (ValueError, TypeError):
                data = None
            if isinstance(data, dict):
                fields = _SUMMARY_JSON_FIELDS
                parts = [str(data[k]).strip() for k in fields if data.get(k)]
                if parts:
                    return "，".join(parts)[:max_chars]
                return "（模型返回 JSON，未提取到可读字段）"[:max_chars]

        # 非 JSON：首句截断（M2 行为保持）。
        first_sentence = text.split("。")[0].split("\n")[0].strip()
        if not first_sentence:
            first_sentence = text
        return first_sentence[:max_chars]
