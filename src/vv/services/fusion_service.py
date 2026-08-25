"""FusionService：双路融合 + 交叉校验（M3 实现，docs/11 §1.1~1.5 / docs/06 §4.3）。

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

**置信度（D-M16）**：`overall = 0.5 + 0.5 × matched/(matched+conflict)`；
无配对/降级 → 0.5 中性；level ≥0.8 high / ≥0.5 medium / <0.5 low。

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
        """融合（双路模式）：降级跳过校验 / 交叉校验 / 置信度（D-M16/D-M22）。"""
        result = FusionResult()
        vision_degraded = vision.degraded.degraded
        vector_degraded = vector.degraded.degraded

        # 任一降级 → 跳过交叉校验（docs/06 §6.5 第 5 条），置信度中性。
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
            result.confidence = Confidence(overall=0.5, level="medium", basis=note)
            return result

        if not self.config.cross_check.enabled:
            note = "交叉校验已关闭（crosscheck.enabled=false）"
            result.notes.append(note)
            result.confidence = Confidence(overall=0.5, level="medium", basis=note)
            return result

        items, summary = self._cross_validate(vision, vector)
        result.cross_check = items
        result.summary = summary

        # C-1 短路：OCR 无数字（annotations 空/纯图 PDF）→ 不产缺失噪音。
        if not self._has_ocr_tokens(vision):
            note = "OCR 无数字可读（可能整页图像），尺寸核对以路径 B 为准"
            result.notes.append(note)
            result.confidence = Confidence(overall=0.5, level="medium", basis=note)
            return result

        if summary.matched > 0:
            result.notes.append(f"{summary.matched} 项尺寸数值交叉一致")

        pairs = summary.matched + summary.conflict
        overall = 0.5 + 0.5 * (summary.matched / pairs) if pairs > 0 else 0.5
        level = "high" if overall >= 0.8 else ("medium" if overall >= 0.5 else "low")
        basis = f"vision+vector 双源，交叉校验 {summary.matched} 项一致 {summary.conflict} 项不一致"
        result.confidence = Confidence(overall=overall, level=level, basis=basis)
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
            artifacts.append(
                Artifact(
                    kind="cross_check",
                    source="fusion",
                    count=fusion.summary.total,
                    note=(
                        f"matched={fusion.summary.matched} "
                        f"missing={fusion.summary.missing} "
                        f"conflict={fusion.summary.conflict}"
                    ),
                )
            )

        generated_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        return Manifest(generated_at=generated_at, artifacts=artifacts)

    # ---------- 内部：辅助 ----------

    @staticmethod
    def _extract_ocr_tokens(vision: VisionReport) -> list[_OcrToken]:
        """从 annotations[].text 提取数字 token（正则，06 §6.5 第 1 条）。"""
        tokens: list[_OcrToken] = []
        for span in vision.annotations:
            for match in _NUMBER_RE.finditer(span.text):
                raw = match.group()
                try:
                    value = float(raw)
                except ValueError:
                    continue
                tokens.append(_OcrToken(value=value, raw=raw, text=span.text))
        return tokens

    @staticmethod
    def _has_ocr_tokens(vision: VisionReport) -> bool:
        """OCR 是否有可解析数字（C-1 短路判定）。"""
        return bool(FusionService._extract_ocr_tokens(vision))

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
