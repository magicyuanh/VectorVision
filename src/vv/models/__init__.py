"""vv.models：数据模型层（pydantic，M1+M2+M3 实现）。

字段级定义见 docs/05 §4；JSON 输出字段名统一 camelCase（docs/05 §8）。
M1 落地：Point/Bounds/LayerInfo/TextInfo/DimInfo/BlockRefInfo/EntityStats +
VectorReport + FileMeta/DegradationInfo。
M2 落地（docs/10 §3.1）：BBox/TextSpan/Answer/ParseResult/HealthStatus + VisionReport。
M3 落地（docs/11 §3.1）：Confidence/CrossCheckItem/CrossCheckSummary/FusionResult/
Artifact/Manifest（models/fusion.py）+ DrawingReport（顶层输出）。
"""

from vv.models.common import CamelModel, DegradationInfo, FileMeta
from vv.models.fusion import (
    Artifact,
    Confidence,
    CrossCheckItem,
    CrossCheckSummary,
    FusionResult,
    Manifest,
)
from vv.models.report import DrawingReport, VectorReport, VisionReport
from vv.models.vector import (
    BlockRefInfo,
    Bounds,
    DimInfo,
    EntityStats,
    LayerInfo,
    Point,
    TextInfo,
)
from vv.models.vision import Answer, BBox, HealthStatus, ParseResult, TextSpan

__all__ = [
    "CamelModel",
    "FileMeta",
    "DegradationInfo",
    "VectorReport",
    "VisionReport",
    "DrawingReport",
    "Confidence",
    "CrossCheckItem",
    "CrossCheckSummary",
    "FusionResult",
    "Artifact",
    "Manifest",
    "Point",
    "Bounds",
    "LayerInfo",
    "TextInfo",
    "DimInfo",
    "BlockRefInfo",
    "EntityStats",
    "BBox",
    "TextSpan",
    "Answer",
    "ParseResult",
    "HealthStatus",
]
