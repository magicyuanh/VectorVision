"""M3 融合模型：Confidence / CrossCheckItem / CrossCheckSummary / FusionResult /
Artifact / Manifest（docs/11 §3.1，M3 实现）+ P1 增量（docs/13，D-P2/D-P3/D-P4）。

pydantic v2 + `CamelModel`（snake_case 字段 / camelCase JSON alias，05 §4.6）：
`schema_version`→`schemaVersion`、`cross_check`→`crossCheck`、
`vision_value`→`visionValue`、`vector_value`→`vectorValue`、
`generated_at`→`generatedAt`。

交叉校验口径（docs/11 D-M14/D-M15）：一致判定 `abs(vector - vision) ≤ abs_tolerance`
（默认 0.01，F3-3 口径；06 §6.5 rel_tolerance=0.02 契约废止）；三态聚合
matched=consistent / missing=vision_only+vector_only / conflict=needs_review。
置信度公式定稿（D-M16）：`overall = 0.5 + 0.5 × matched / (matched + conflict)`；
无配对/降级 → 0.5 中性；level ≥0.8 high / ≥0.5 medium / <0.5 low。
P1 增量（docs/13）：
- CrossCheckSummary + `coverage: float | None` = (matched+conflict)/total；total=0 → None（D-P2/Q2A）
- Confidence + `verdict: str` ∈ {consistent, conflicted, unverifiable}（D-P3/Q3A）
- level 联动（D-P4/Q5A）：verdict=conflicted → level="low"（overall 公式不动）
"""

from __future__ import annotations

from pydantic import Field, model_validator

from vv.constants import SCHEMA_VERSION
from vv.models.common import CamelModel


class Confidence(CamelModel):
    """整体置信度（docs/05 §4.4.1 / docs/11 D-M16 / docs/13 D-P3/D-P4）。"""

    overall: float = 0.5  # 0~1 整体置信度（D-M16 公式）
    level: str = "medium"  # high / medium / low（≥0.8 / ≥0.5 / <0.5；Q5A：verdict=conflicted → low）
    basis: str = ""  # 计算依据说明（P1 增强：含一致/不一致计数 + 覆盖率）
    verdict: str = "unverifiable"  # P1 新增：consistent / conflicted / unverifiable（D-P3）


class CrossCheckItem(CamelModel):
    """单条交叉校验结果（docs/05 §4.4.2 定稿 + summary 三态聚合 D-M15）。

    仅非 consistent 项入 crossCheck 表（05 §4.4.2「一致项不入表减少噪音」）；
    consistent 数写 summary.matched + fusion.notes。
    """

    type: str = "dimension_value"  # dimension_value（P0）/ text_content（P1）
    key: str = ""  # "dim:handle=<handle>" 或 "ocr:<index>"（vision 侧无对应时）
    vision_value: str | None = None  # OCR token 原文（string 保精度，O7）；vector_only 时 null
    vector_value: float | None = None  # measurement（float 原文不四舍五入）；vision_only 时 null
    delta: float | None = None  # vision - vector（数值类；非数值/单侧缺失为 null）
    status: str = "consistent"  # consistent / needs_review / vision_only / vector_only（05 四值）
    message: str = ""  # 人读说明（含两源值 + delta + 处理建议，F5-2）


class CrossCheckSummary(CamelModel):
    """三态聚合（docs/11 D-M15：任务书「匹配/缺失/冲突」）+ coverage（docs/13 D-P2）。

    matched=consistent；missing=vision_only+vector_only；conflict=needs_review；
    total = matched + missing + conflict（构造时自动计算，调用方无需手动维护）；
    coverage = (matched + conflict) / total；total=0（C-1 短路）→ None。
    """

    matched: int = 0
    missing: int = 0
    conflict: int = 0
    total: int = 0
    coverage: float | None = None  # P1 新增：(matched+conflict)/total；total=0 → None

    @model_validator(mode="after")
    def _sync_total_and_coverage(self) -> CrossCheckSummary:
        """保持 total = matched + missing + conflict；coverage 派生（D-P2/Q2A）。"""
        self.total = self.matched + self.missing + self.conflict
        self.coverage = (
            (self.matched + self.conflict) / self.total if self.total > 0 else None
        )
        return self


class FusionResult(CamelModel):
    """融合结果（docs/05 §4.4 修订 + summary，M3 实现）。"""

    confidence: Confidence = Field(default_factory=Confidence)
    cross_check: list[CrossCheckItem] = Field(default_factory=list)  # 仅非 consistent 项
    summary: CrossCheckSummary = Field(default_factory=CrossCheckSummary)  # M3 新增
    notes: list[str] = Field(default_factory=list)  # 融合说明（一致数/降级/OCR 无数字等）


class Artifact(CamelModel):
    """产物清单条目（摘要级，docs/11 D-M21：不承诺中间文件路径）。"""

    kind: str  # source / converted_dxf / render_png / render_pdf /
    # ocr_annotations / vision_answer / vector_report / cross_check
    source: str  # input / vector / vision / fusion
    count: int | None = None  # 关键计数（如 OCR 文本块数、dimensions 数、渲染产物数）
    note: str | None = None  # 补充（如模型名、降级提示）


class Manifest(CamelModel):
    """双路产物清单（docs/11 D-M20/D-M21）。"""

    schema_version: str = SCHEMA_VERSION  # 与顶层 schemaVersion 一致
    generated_at: str = ""  # ISO8601 UTC（报告生成时刻，O6）
    artifacts: list[Artifact] = Field(default_factory=list)


__all__ = [
    "Confidence",
    "CrossCheckItem",
    "CrossCheckSummary",
    "FusionResult",
    "Artifact",
    "Manifest",
]
