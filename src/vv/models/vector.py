"""矢量模型：路径 B 五类结果（docs/05 §4.3 / docs/09 §2.1）。

pydantic v2；JSON 输出统一 camelCase（docs/05 §4.6 / docs/09 §2.1 对齐表）：
`color_index`→`colorIndex`、`is_on`→`isOn`、`insert_point`→`insertPoint`、
`dim_text`→`dimText`、`dim_type`→`dimType`、`def_point`→`defPoint`、
`ext_line_points`→`extLinePoints`、`entity_stats`→`entityStats`、`is_empty`→`isEmpty`。

measurement 口径（docs/09 §2.1 R4）：= ezdxf `get_measurement()` 几何重算精确值，
float 原文不四舍五入；dim_text 保留 DXF 文本原样（含 `<>` 占位符）。
"""

from __future__ import annotations

from pydantic import Field

from vv.models.common import CamelModel


class Point(CamelModel):
    """三维点。"""

    x: float
    y: float
    z: float = 0.0


class Bounds(CamelModel):
    """包围盒（min/max 两点）。"""

    min: Point
    max: Point


class LayerInfo(CamelModel):
    """图层信息（docs/09 §2.1）。"""

    name: str
    color_index: int  # DXF ACI 色号
    color_rgb: str | None = None  # "#RRGGBB"，可解析时
    is_on: bool = True
    is_frozen: bool = False
    is_locked: bool = False
    entity_count: int = 0


class TextInfo(CamelModel):
    """文字实体（TEXT/MTEXT）。content 中文完整、无乱码（F3-2）。"""

    content: str
    insert_point: Point
    style: str | None = None
    height: float | None = None
    layer: str
    kind: str  # "TEXT" | "MTEXT"


class DimInfo(CamelModel):
    """尺寸标注（F3-3 核心卖点）。"""

    measurement: float  # ezdxf get_measurement() 几何重算精确值（不四舍五入）
    dim_text: str | None = None  # DXF 文本原样（保留 <> 占位符）
    dim_type: str  # linear/angular/radius/diameter/ordinate
    def_point: Point  # 定义点
    ext_line_points: list[Point] = Field(default_factory=list)  # 延伸线端点
    layer: str
    handle: str  # 交叉校验关联


class BlockRefInfo(CamelModel):
    """块引用（BOM 雏形 F3-4；按块名去重，count=引用总数，insert_point/attributes 取首引用，Q3）。"""

    name: str
    insert_point: Point
    attributes: dict[str, str] = Field(default_factory=dict)  # {attrTag: value}
    count: int = 1  # 同名块引用计数
    layer: str


class EntityStats(CamelModel):
    """实体统计（docs/09 §2.1；is_empty 口径见 R6）。"""

    counts: dict[str, int] = Field(default_factory=dict)  # {"LINE": n, "DIMENSION": n, ...}
    bounds: Bounds | None = None  # 空图时 None
    is_empty: bool = False


__all__ = [
    "Point",
    "Bounds",
    "LayerInfo",
    "TextInfo",
    "DimInfo",
    "BlockRefInfo",
    "EntityStats",
]
