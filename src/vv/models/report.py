"""报告模型：M1 落 VectorReport + M2 落 VisionReport + M3 落 DrawingReport
（docs/05 §4.1~4.4 / docs/10 §3.1 / docs/11 §3.1）。

DrawingReport 为**唯一顶层输出**（docs/11 D-M17/D-M19/D-M20）：所有模式
（auto/fusion/vision/vector）统一包 DrawingReport；单路时另一块=null、
fusion=null。schemaVersion="2.0.0"（D-M19，与包版本解耦）。
JSON 输出统一 camelCase（docs/05 §4.6）：`entity_stats`→`entityStats`、
`schema_version`→`schemaVersion`、`drawing_type`→`drawingType` 等。
"""

from __future__ import annotations

from pydantic import Field

from vv.constants import SCHEMA_VERSION
from vv.models.common import CamelModel, DegradationInfo, FileMeta
from vv.models.fusion import FusionResult, Manifest
from vv.models.vector import BlockRefInfo, DimInfo, EntityStats, LayerInfo, TextInfo
from vv.models.vision import Answer, TextSpan


class VectorReport(CamelModel):
    """路径 B 矢量提取报告（docs/09 §2.1）。"""

    degraded: DegradationInfo = Field(default_factory=DegradationInfo)
    layers: list[LayerInfo] = Field(default_factory=list)
    texts: list[TextInfo] = Field(default_factory=list)
    dimensions: list[DimInfo] = Field(default_factory=list)
    blocks: list[BlockRefInfo] = Field(default_factory=list)
    entity_stats: EntityStats = Field(default_factory=EntityStats)


class VisionReport(CamelModel):
    """路径 A 视觉理解报告（docs/05 §4.2 / docs/10 §3.1，与 VectorReport 平级）。"""

    degraded: DegradationInfo = Field(default_factory=DegradationInfo)
    summary: str = ""  # 图面语义一句话摘要（answer.text 首句截断 ≤200 字；JSON 感知见 M3）
    answer: Answer = Field(default_factory=Answer)
    annotations: list[TextSpan] = Field(default_factory=list)


class DrawingReport(CamelModel):
    """顶层输出（docs/05 §4.1 修订：+manifest/degraded/drawingType，M3 实现 D-M19/D-M20）。

    所有模式统一顶层输出（D-M17）：mode=vector 时 vision=null；mode=vision 时
    vector=null；fusion 仅 auto/fusion 模式产出，单路为 null。
    """

    schema_version: str = SCHEMA_VERSION  # "2.0.0"
    meta: FileMeta  # 源文件信息（file/mtime/sizeBytes/sha256）
    mode: str = "auto"  # auto / fusion / vision / vector（请求模式）
    manifest: Manifest = Field(default_factory=Manifest)  # 双路产物清单（D-M21）
    degraded: DegradationInfo = Field(default_factory=DegradationInfo)  # 降级聚合（D-M20）
    drawing_type: str = "unknown"  # 图类型结论（C-2 兜底产物，D-M23）
    vision: VisionReport | None = None  # mode=vector 时为 null
    vector: VectorReport | None = None  # mode=vision 时为 null
    fusion: FusionResult | None = None  # 仅 auto/fusion 模式


__all__ = ["VectorReport", "VisionReport", "DrawingReport"]
