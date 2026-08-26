"""FusionService：双路融合 + 交叉校验（M3 实现，docs/11 §1.1~1.5 / docs/06 §4.3）+ P1（docs/13）。

**统一入口（D-M18）**：CLI 所有模式（auto/fusion/vision/vector）只调
`FusionService.analyze(mode=...)`；auto/fusion 双路并行 + 交叉校验，
vision/vector 单路直通 + DrawingReport 包装（D-M17）。

**并行编排（D-M13）**：`ThreadPoolExecutor(max_workers=2)` 并行调 VectorService +
VisionService；两路各自管理 DXF 转换/临时目录/降级（不共享 DXF）；FusionService
只透传 `OdaNotInstalledError`（CLI 退出码 2），其余异常经 `_safe_get` 转该路降级报告。

**交叉校验（D-M14/D-M15）**：OCR 数字（annotations[].text 正则提取）×
DXF measurement 贪心最近值配对；`abs(delta) <= abs_tolerance`（默认 0.01）判一致；
三态 CrossCheckSummary（matched/missing/conflict），missing 含 vision_only+vector_only
（信息项非警告）、conflict=needs_review（两源值+delta+message）；一致项不入表
（05 §4.4.2），数量写 summary.matched + fusion.notes。
**覆盖率（P1 D-P2/Q2A）**：`coverage = (matched + conflict) / total`；total=0（C-1 短路）→ None。

**置信度（D-M16）**：`overall = 0.5 + 0.5 × matched/(matched+conflict)`；
无配对/降级 → 0.5 中性；level ≥0.8 high / ≥0.5 medium / <0.5 low。
**verdict（P1 D-P3/D-P4/Q3A/Q5A）**：有配对 conflict=0 → consistent；
有配对 conflict>0 → conflicted（level 联动强制 low，overall 公式不动）；
无配对/降级/校验关闭 → unverifiable。

**遗留缓解**：C-1 OCR 无数字短路 + notes「以路径 B 为准」；C-2 `_structure_answer`
→ drawingType；C-3 summary JSON 感知在 VisionService（docs/11 §1.5）。
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime
from functools import partial
from pathlib import Path, PurePath
from typing import Any

from vv.config import FusionConfig
from vv.exceptions import OdaNotInstalledError
from vv.models.common import DegradationInfo, FileMeta
from vv.models.fusion import (
    Artifact,
    Confidence,
    CrossCheckItem,
    CrossCheckSummary,
    FusionResult,
    Manifest,
)
from vv.models.report import DrawingReport, VectorReport, VisionReport
from vv.models.vision import Answer

# OCR 数字提取正则（docs/06 §6.5 第 1 条：去单位/公差后缀，只取数字）。
_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")
# 标题栏 JSON 片段正则（尽力解析 `{...}`，复用 VisionAdapter 口径）。
_JSON_FRAGMENT_RE = re.compile(r"\{[^{}]*\}")
# Markdown 图片引用正则（MinerU 整页图像场景：`![](images/<sha256>.jpg)`，
# 括号内是图片文件哈希，不是图纸尺寸——C-1 边界增强，REAL-23 归因）。
_MD_IMAGE_REF_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
# HTML 表格行正则（MinerU 表格块输出 `<table>...</table>`，BOM 明细栏场景，
# 序号/材料牌号等数字被贪心配对成尺寸——REAL-24 归因）。
_HTML_TABLE_BLOCK_RE = re.compile(r"<table[\s>].*?</table>", re.IGNORECASE | re.DOTALL)
# HTML 标签间文本正则（表格单元格内容，供尺寸语义判定）。
_HTML_CELL_TEXT_RE = re.compile(r">([^<>]*)<")
# 尺寸语义上下文正则（单元格含长度单位/直径符号/公差/毫米标注 → 保留为真实尺寸数字）：
# mm / ㎜ / ø / Φ / φ / ± / M（螺纹公称）等上下文。
_SIZE_SEMANTIC_RE = re.compile(
    r"(?:mm|㎜|毫米|ø|Ø|φ|Φ|±|\bM\d)", re.IGNORECASE
)
# 公差后缀剥离正则（06 §6.5 第 1 条「去公差后缀」：`30±0.05` → 主值 30，
# ±0.05 是公差不是尺寸数字；BOM 表格尺寸单元格场景 REAL-24 归因）。
_TOLERANCE_SUFFIX_RE = re.compile(r"±\s*-?\d+(?:\.\d+)?")
# 图类型关键词（C-2 兜底，docs/11 §1.5；顺序=特异度优先：轴类 先于 零件图）。
_DRAWING_TYPE_KEYWORDS = ("轴类", "零件图", "装配图", "电气图")
# 图类型 JSON 字段候选（C-2 兜底）。
_DRAWING_TYPE_JSON_KEYS = ("drawingType", "图类型", "type", "drawing_type")

_REASON_VECTOR_SERVICE_UNAVAILABLE = "vector_service_unavailable"
_REASON_VISION_SERVICE_UNAVAILABLE = "vision_service_unavailable"


class _OcrToken:
    """OCR 数字 token（value 数值 + raw 原文 + 来源行 text）。"""

    __slots__ = ("value", "raw", "text")

    def __init__(self, value: float, raw: str, text: str) -> None:
        self.value = value
        self.raw = raw
        self.text = text


class FusionService:
    """双路融合 + 交叉校验 + 置信度（CLI 统一入口，D-M18）。"""

    def __init__(
        self,
        vision: Any,
        vector: Any,
        config: FusionConfig | None = None,
    ) -> None:
        """vision: VisionService；vector: VectorService；config: FusionConfig（默认实例）。"""
        self.vision = vision
        self.vector = vector
        self.config = config if config is not None else FusionConfig()

    def analyze(
        self,
        dwg_path: Path,
        *,
        mode: str = "auto",
        dxf_path: Path | None = None,
        output_dir: Path | None = None,
        include_absolute_path: bool = False,
    ) -> DrawingReport:
        """统一入口（docs/11 §1.1 D-M18）：

        - mode in ("auto", "fusion")：双路并行 + 交叉校验 → DrawingReport（三块齐全）
        - mode == "vision"：单路视觉 → DrawingReport（vision 有值，vector/fusion=null）
        - mode == "vector"：单路矢量 → DrawingReport（vector 有值，vision/fusion=null）

        dxf_path 显式直通（.dxf 输入跳过 ODA）；output_dir 用于 meta.file 相对路径；
        include_absolute_path=true 时 FileMeta.absolutePath 输出。
        """
        dwg_path = Path(dwg_path)

        if mode in ("auto", "fusion"):
            # 双路并行（D-M13）：不共享 DXF，两 Service 各自转换/降级。
            with ThreadPoolExecutor(max_workers=2) as ex:
                f_vec = ex.submit(partial(self.vector.analyze, dwg_path, dxf_path=dxf_path))
                f_vis = ex.submit(partial(self.vision.analyze, dwg_path, dxf_path=dxf_path))
                vector_report: VectorReport = self._safe_get(f_vec, "vector")
                vision_report: VisionReport = self._safe_get(f_vis, "vision")
            fusion = self._fuse(vision_report, vector_report)
            return self._build_report(
                mode,
                vision=vision_report,
                vector=vector_report,
                fusion=fusion,
                dwg_path=dwg_path,
                output_dir=output_dir,
                include_absolute_path=include_absolute_path,
            )

        if mode == "vision":
            vision_report = self.vision.analyze(dwg_path, dxf_path=dxf_path)
            return self._build_report(
                mode,
                vision=vision_report,
                vector=None,
                fusion=None,
                dwg_path=dwg_path,
                output_dir=output_dir,
                include_absolute_path=include_absolute_path,
            )

        if mode == "vector":
            vector_report = self.vector.analyze(dwg_path, dxf_path=dxf_path)
            return self._build_report(
                mode,
                vision=None,
                vector=vector_report,
                fusion=None,
                dwg_path=dwg_path,
                output_dir=output_dir,
                include_absolute_path=include_absolute_path,
            )

        raise ValueError(f"未知模式：{mode!r}（可选 auto/fusion/vision/vector）")

    def _cross_validate(
        self, vision: VisionReport, vector: VectorReport
    ) -> tuple[list[CrossCheckItem], CrossCheckSummary]:
        """交叉校验：OCR 数字 vs DXF measurement（abs≤0.01，D-M14/D-M15）。

        返回 (仅非一致项入表, 三态计数)。一致项不入表（05 §4.4.2 语义），
        数量写 summary.matched + fusion.notes。OCR 无数字短路（C-1）返回
        ([], CrossCheckSummary(0,0,0))，上层 notes 注明。
        """
        tokens = self._extract_ocr_tokens(vision)
        if not tokens:
            # C-1 短路：OCR 无数字可读（annotations 空/纯图 PDF），不产缺失噪音。
            return [], CrossCheckSummary()

        items: list[CrossCheckItem] = []
        matched = 0
        conflict = 0
        vision_only = 0
        vector_only = 0
        used = [False] * len(tokens)
        tolerance = self.config.cross_check.abs_tolerance

        # 逐 dimension 配对：未配对 token 中找 abs 差最小者（贪心最近值，06 §6.5 第 2 条）。
        for dim in vector.dimensions:
            best_idx = -1
            best_delta = math.inf
            for i, token in enumerate(tokens):
                if used[i]:
                    continue
                delta = abs(token.value - dim.measurement)
                if delta < best_delta:
                    best_delta = delta
                    best_idx = i
            if best_idx == -1:
                # 无 token 可配 → vector_only（DXF 有尺寸、OCR 未读到，缺失）
                vector_only += 1
                items.append(
                    CrossCheckItem(
                        type="dimension_value",
                        key=f"dim:handle={dim.handle}",
                        vision_value=None,
                        vector_value=dim.measurement,
                        delta=None,
                        status="vector_only",
                        message=(
                            f"DXF 尺寸 {dim.measurement} 在 OCR 中未读到对应数字"
                            "（缺失，信息项非警告）"
                        ),
                    )
                )
                continue

            token = tokens[best_idx]
            used[best_idx] = True
            delta = token.value - dim.measurement
            # 一致判定 abs(delta) ≤ abs_tolerance（D-M14/R20）。
            # delta 先 round(9) 吸收二进制浮点尾差（如 67.01 - 67.0 = 0.010000000000005116
            # 应判一致；67.011 应判冲突）。
            rounded_delta = round(delta, 9)
            if abs(rounded_delta) <= tolerance:
                # 一致 → 不入表（05 §4.4.2 减少噪音）
                matched += 1
            else:
                conflict += 1
                items.append(
                    CrossCheckItem(
                        type="dimension_value",
                        key=f"dim:handle={dim.handle}",
                        vision_value=token.raw,
                        vector_value=dim.measurement,
                        delta=rounded_delta,
                        status="needs_review",
                        message=(
                            f"视觉 OCR 读数 {token.raw} 与 DXF 精确值 {dim.measurement}"
                            f" 不一致，差 {rounded_delta}，请人工复核"
                        ),
                    )
                )

        # 剩余未配对 token → vision_only（技术要求/比例/材料牌号等非尺寸文字，信息项非警告）。
        for i, token in enumerate(tokens):
            if used[i]:
                continue
            vision_only += 1
            items.append(
                CrossCheckItem(
                    type="dimension_value",
                    key=f"ocr:{i}",
                    vision_value=token.raw,
                    vector_value=None,
                    delta=None,
                    status="vision_only",
                    message=(
                        f"OCR 数字 {token.raw} 在 DXF 尺寸中无对应"
                        "（可能是技术要求/比例/材料牌号等非尺寸文字，信息项非警告）"
                    ),
                )
            )

        summary = CrossCheckSummary(
            matched=matched,
            missing=vision_only + vector_only,
            conflict=conflict,
        )
        return items, summary

    def _structure_answer(self, answer: Answer | None) -> str:
        """C-2 兜底：answer.text → 图类型（JSON 字段提取 → 关键词匹配 → "unknown"）。"""
        if answer is None:
            return "unknown"
        text = answer.text or ""
        if not text.strip():
            return "unknown"

        # 1. JSON 字段提取（drawingType/图类型/type，docs/11 §1.5）。
        for match in _JSON_FRAGMENT_RE.findall(text):
            try:
                data = json.loads(match)
            except (ValueError, TypeError):
                continue
            if not isinstance(data, dict):
                continue
            for key in _DRAWING_TYPE_JSON_KEYS:
                value = data.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()

        # 2. 关键词匹配（零件图/装配图/电气图/轴类）。
        for keyword in _DRAWING_TYPE_KEYWORDS:
            if keyword in text:
                return keyword

        # 3. 兜底 unknown。
        return "unknown"

    def _aggregate_degraded(self, vision: VisionReport, vector: VectorReport) -> DegradationInfo:
        """降级聚合（D-M20）：任一降级 → degraded=true；单路降级 →
        fallback_mode=vector_only/vision_only；双路降级 → reason 取首个 + detail 聚合两路。"""
        vision_degraded = vision.degraded.degraded
        vector_degraded = vector.degraded.degraded

        if not vision_degraded and not vector_degraded:
            return DegradationInfo()

        info = DegradationInfo()
        info.degraded = True

        if vision_degraded and not vector_degraded:
            info.reason = vision.degraded.reason
            info.detail = vision.degraded.detail
            info.fallback_mode = "vector_only"
        elif vector_degraded and not vision_degraded:
            info.reason = vector.degraded.reason
            info.detail = vector.degraded.detail
            info.fallback_mode = "vision_only"
        else:
            # 双路降级：reason 取首路（vision），detail 聚合两路。
            info.reason = vision.degraded.reason or vector.degraded.reason or "dual_degraded"
            parts: list[str] = []
            if vision.degraded.detail:
                parts.append(f"视觉路: {vision.degraded.detail}")
            if vector.degraded.detail:
                parts.append(f"矢量路: {vector.degraded.detail}")
            info.detail = "；".join(parts) if parts else None
            info.fallback_mode = None
        return info

    def _fuse(self, vision: VisionReport, vector: VectorReport) -> FusionResult:
        """融合（双路模式）：降级跳过校验 / 交叉校验 / 置信度（D-M16/D-M22）+ verdict（P1 D-P3/D-P4）。

        verdict 判定矩阵（docs/13 §4.2）：
        - 降级 / 校验关闭 / C-1 无数字短路 → `unverifiable`（0.5 中性 + notes 注明原因）
        - 有配对且 conflict=0 → `consistent`（level 按公式）
        - 有配对且 conflict>0 → `conflicted`（level 强制 low，Q5A；overall 公式不动）
        """
        result = FusionResult()
        vision_degraded = vision.degraded.degraded
        vector_degraded = vector.degraded.degraded

        # 任一降级 → 跳过交叉校验（docs/06 §6.5 第 5 条），置信度中性 + verdict=unverifiable。
        if vision_degraded or vector_degraded:
            if vision_degraded and vector_degraded:
                note = "双路均降级，融合结果不可用"
            elif vision_degraded:
                note = (
                    f"视觉路降级（reason={vision.degraded.reason}），未做交叉校验；"
                    "尺寸核对以路径 B 为准"
                )
            else:
                note = f"矢量路降级（reason={vector.degraded.reason}），未做交叉校验"
            result.notes.append(note)
            result.confidence = Confidence(
                overall=0.5, level="medium", basis=note, verdict="unverifiable"
            )
            return result

        if not self.config.cross_check.enabled:
            note = "交叉校验已关闭（crosscheck.enabled=false）"
            result.notes.append(note)
            result.confidence = Confidence(
                overall=0.5, level="medium", basis=note, verdict="unverifiable"
            )
            return result

        items, summary = self._cross_validate(vision, vector)
        result.cross_check = items
        result.summary = summary

        # C-1 短路：OCR 无真实尺寸数字（annotations 空 / 纯图 PDF / 图片引用+表格
        # 过滤后无数字，REAL-23/24）→ 不产缺失噪音 + verdict=unverifiable。
        if not self._has_ocr_tokens(vision):
            if vision.annotations and any(
                _MD_IMAGE_REF_RE.search(span.text) or _HTML_TABLE_BLOCK_RE.search(span.text)
                for span in vision.annotations
            ):
                # annotations 有值但全部为图片引用/BOM 表格等非尺寸内容（C-1 边界增强，
                # REAL-23/24 归因：MinerU 整页图像引用 + 表格 HTML，真实尺寸未 OCR 出）。
                note = (
                    "OCR 无可解析的尺寸数字（图片引用/BOM 表格等非尺寸内容已过滤），"
                    "尺寸核对以路径 B 为准"
                )
            else:
                # annotations 为空或纯文字无数字（原有 C-1 语义）。
                note = "OCR 无数字可读（可能整页图像），尺寸核对以路径 B 为准"
            result.notes.append(note)
            result.confidence = Confidence(
                overall=0.5, level="medium", basis=note, verdict="unverifiable"
            )
            return result

        if summary.matched > 0:
            result.notes.append(f"{summary.matched} 项尺寸数值交叉一致")

        pairs = summary.matched + summary.conflict
        overall = 0.5 + 0.5 * (summary.matched / pairs) if pairs > 0 else 0.5
        level = "high" if overall >= 0.8 else ("medium" if overall >= 0.5 else "low")
        # verdict 判定（D-P3）：有配对且 conflict>0 → conflicted；否则 consistent。
        verdict = "conflicted" if summary.conflict > 0 else "consistent"
        if verdict == "conflicted":
            # Q5A level 联动：verdict=conflicted → level 强制 low（overall 公式不动）。
            level = "low"
        # basis 增强（D-P5）：含覆盖率与语义；pairs>0 时 total≥pairs>0，coverage 必非 None。
        coverage_pct = (summary.coverage * 100) if summary.coverage is not None else 0.0
        basis = (
            f"vision+vector 双源，可配对 {pairs}/{summary.total}"
            f"（覆盖率 {coverage_pct:.1f}%），"
            f"{summary.matched} 项一致 {summary.conflict} 项不一致"
        )
        result.confidence = Confidence(overall=overall, level=level, basis=basis, verdict=verdict)
        return result

    def _build_report(
        self,
        mode: str,
        *,
        vision: VisionReport | None,
        vector: VectorReport | None,
        fusion: FusionResult | None,
        dwg_path: Path,
        output_dir: Path | None,
        include_absolute_path: bool,
    ) -> DrawingReport:
        """组装 DrawingReport（meta/manifest/degraded/drawingType/模式块，D-M17/D-M20）。"""
        meta = self._make_file_meta(dwg_path, output_dir, include_absolute_path)

        if mode in ("auto", "fusion") and vision is not None and vector is not None:
            degraded = self._aggregate_degraded(vision, vector)
        elif mode == "vision" and vision is not None:
            degraded = vision.degraded
        elif mode == "vector" and vector is not None:
            degraded = vector.degraded
        else:
            degraded = DegradationInfo()

        drawing_type = self._structure_answer(vision.answer if vision is not None else None)
        manifest = self._build_manifest(dwg_path, vision, vector, fusion)

        return DrawingReport(
            meta=meta,
            mode=mode,
            manifest=manifest,
            degraded=degraded,
            drawing_type=drawing_type,
            vision=vision,
            vector=vector,
            fusion=fusion,
        )

    def _safe_get(self, future: Future[Any], route: str) -> Any:
        """future.result() 正常返回；OdaNotInstalledError 透传（CLI 退出码 2）；
        其他异常 → 构造该路降级报告（vector_service_unavailable / vision_service_unavailable）。"""
        try:
            return future.result()
        except OdaNotInstalledError:
            raise
        except Exception as exc:  # noqa: BLE001 —— Service 层转降级标记，不抛（docs/11 §7 第 8 条）
            if route == "vector":
                return self._degraded_vector(_REASON_VECTOR_SERVICE_UNAVAILABLE, detail=str(exc))
            return self._degraded_vision(_REASON_VISION_SERVICE_UNAVAILABLE, detail=str(exc))

    def _make_file_meta(
        self, dwg_path: Path, output_dir: Path | None, include_absolute_path: bool
    ) -> FileMeta:
        """FileMeta：meta.file 相对输出 JSON 所在目录（output_dir 参数）；sha256 源文件哈希。"""
        dwg_path = Path(dwg_path)
        if output_dir is not None:
            try:
                rel = os.path.relpath(dwg_path, Path(output_dir))
                file_name = PurePath(rel).as_posix()
            except ValueError:  # 跨盘符 relpath 失败 → 退化为文件名
                file_name = dwg_path.name
        else:
            file_name = dwg_path.name

        stat = dwg_path.stat()
        mtime = datetime.fromtimestamp(stat.st_mtime, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        sha256: str | None = None
        try:
            sha256 = hashlib.sha256(dwg_path.read_bytes()).hexdigest()
        except OSError:
            sha256 = None

        meta = FileMeta(file=file_name, mtime=mtime, size_bytes=stat.st_size, sha256=sha256)
        if include_absolute_path:
            meta.absolute_path = str(dwg_path.resolve())
        return meta

    def _build_manifest(
        self,
        dwg_path: Path,
        vision: VisionReport | None,
        vector: VectorReport | None,
        fusion: FusionResult | None,
    ) -> Manifest:
        """双路产物清单（摘要级，D-M21：kind/source/count/note，不承诺文件路径）。"""
        artifacts: list[Artifact] = []
        artifacts.append(Artifact(kind="source", source="input", count=1, note=Path(dwg_path).name))

        if vector is not None:
            note = f"{len(vector.dimensions)} 尺寸"
            if vector.degraded.degraded:
                note = f"降级（{vector.degraded.reason}）"
            artifacts.append(
                Artifact(
                    kind="vector_report",
                    source="vector",
                    count=len(vector.dimensions),
                    note=note,
                )
            )

        if vision is not None:
            ocr_note = "MinerU OCR"
            if vision.degraded.degraded:
                ocr_note = f"降级（{vision.degraded.reason}）"
            artifacts.append(
                Artifact(
                    kind="ocr_annotations",
                    source="vision",
                    count=len(vision.annotations),
                    note=ocr_note,
                )
            )
            artifacts.append(
                Artifact(
                    kind="vision_answer",
                    source="vision",
                    count=1,
                    note=vision.answer.model,
                )
            )

        if fusion is not None:
            coverage_note = (
                f"coverage={fusion.summary.coverage:.3f}"
                if fusion.summary.coverage is not None
                else "coverage=null"
            )
            artifacts.append(
                Artifact(
                    kind="cross_check",
                    source="fusion",
                    count=fusion.summary.total,
                    note=(
                        f"matched={fusion.summary.matched} "
                        f"missing={fusion.summary.missing} "
                        f"conflict={fusion.summary.conflict} "
                        f"{coverage_note}"
                    ),
                )
            )

        generated_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        return Manifest(generated_at=generated_at, artifacts=artifacts)

    # ---------- 内部：辅助 ----------

    @staticmethod
    def _strip_markdown_image_refs(text: str) -> str:
        """剔除 Markdown 图片引用（`![](...)`）——图片文件哈希/路径不是图纸尺寸。

        轴.dwg（REAL-23）实测：MinerU 输出整页图像时 annotations 为
        `![](images/<sha256>.jpg)`，正则会把哈希数字当 OCR 尺寸参与配对，
        导致 6 尺寸全 needs_review、交叉一致率 0.0% 误报。C-1 边界增强在此剔除。
        """
        return _MD_IMAGE_REF_RE.sub("", text)

    @classmethod
    def _extract_table_tokens(cls, text: str) -> list[_OcrToken]:
        """从 HTML 表格块提取数字 token：只保留含尺寸语义上下文的单元格。

        BOM 明细栏（REAL-24 压力机整机.dwg）实测：MinerU 把表格输出为
        `<table>...</table>` HTML，序号（1/2/3…）与材料牌号（45#/40Cr/6206CE 的
        45/40/6206 等）被当尺寸数字配对 → 18 needs_review + 354 vision_only 噪音。

        规则（合理近似，注释说明）：
        - 表格单元格文本含尺寸语义上下文（mm/㎜/毫米/直径符号 øØφΦ/公差 ±/螺纹 M\d）
          → 视为真实尺寸数字，保留；
        - 否则（序号/材料牌号/数量/百分比等非尺寸语义）→ 忽略；
        - 表格外文本走普通提取（_NUMBER_RE 全量）。
        """
        tokens: list[_OcrToken] = []
        for table_match in _HTML_TABLE_BLOCK_RE.finditer(text):
            table_html = table_match.group()
            for cell_match in _HTML_CELL_TEXT_RE.finditer(table_html):
                cell_text = cell_match.group(1).strip()
                if not cell_text:
                    continue
                if not _SIZE_SEMANTIC_RE.search(cell_text):
                    # 非尺寸语义单元格（序号/材料牌号/数量）→ 忽略其中的数字。
                    continue
                # 尺寸单元格：剥离公差后缀（`30±0.05` → 只取主值 30，06 §6.5 去公差）。
                cell_body = _TOLERANCE_SUFFIX_RE.sub("", cell_text)
                for match in _NUMBER_RE.finditer(cell_body):
                    raw = match.group()
                    try:
                        value = float(raw)
                    except ValueError:
                        continue
                    tokens.append(_OcrToken(value=value, raw=raw, text=cell_text))
        return tokens

    @classmethod
    def _extract_ocr_tokens(cls, vision: VisionReport) -> list[_OcrToken]:
        """从 annotations[].text 提取数字 token（正则，06 §6.5 第 1 条）。

        C-1 边界增强（REAL-23/24 归因）：提取前先剔除 Markdown 图片引用，
        HTML 表格块走尺寸语义过滤（保留含 mm/直径/公差/螺纹上下文的数字，
        忽略 BOM 序号/材料牌号等非尺寸数字）。
        """
        tokens: list[_OcrToken] = []
        for span in vision.annotations:
            text = cls._strip_markdown_image_refs(span.text)
            # 表格块：按单元格尺寸语义过滤（含直径/单位上下文的数字才保留）。
            tokens.extend(cls._extract_table_tokens(text))
            # 表格块之外的文本：普通全量提取。
            table_removed = _HTML_TABLE_BLOCK_RE.sub("", text)
            for match in _NUMBER_RE.finditer(table_removed):
                raw = match.group()
                try:
                    value = float(raw)
                except ValueError:
                    continue
                tokens.append(_OcrToken(value=value, raw=raw, text=table_removed))
        return tokens

    @classmethod
    def _has_ocr_tokens(cls, vision: VisionReport) -> bool:
        """OCR 是否有可解析数字（C-1 短路判定）。

        C-1 边界增强：`_extract_ocr_tokens` 已过滤图片引用/表格非尺寸数字，
        因此「annotations 有值但全部是图片引用/表格」→ False → 走 D-M22 短路
        （crossCheck=[] + notes「以路径 B 为准」，不产缺失噪音）。
        """
        return bool(cls._extract_ocr_tokens(vision))

    @staticmethod
    def _degraded_vector(reason: str, *, detail: str | None = None) -> VectorReport:
        """构造降级 VectorReport（_safe_get 兜底，M3 新增 reason=vector_service_unavailable）。"""
        report = VectorReport()
        report.degraded.degraded = True
        report.degraded.reason = reason
        report.degraded.detail = detail
        return report

    @staticmethod
    def _degraded_vision(reason: str, *, detail: str | None = None) -> VisionReport:
        """构造降级 VisionReport（_safe_get 兜底，对称补齐 vision_service_unavailable）。"""
        report = VisionReport()
        report.degraded.degraded = True
        report.degraded.reason = reason
        report.degraded.detail = detail
        return report
