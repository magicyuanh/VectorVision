"""DXF 精确提取 Adapter（M1 实现，docs/06 §3.2 / docs/09 §2.3）。

封装 ezdxf：加载 DXF + 五类提取器，返回结构化数据对象（models/vector.py）。
关键约定（docs/09 §2.3）：所有提取器**只返回 pydantic 模型**，不向 Service 抛 DXF 细节；
异常统一抛 `ExtractionError`。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import ezdxf
import ezdxf.bbox
import ezdxf.colors
from ezdxf import recover
from ezdxf.entities import Dimension
from ezdxf.filemanagement import readfile
from ezdxf.lldxf.const import DXFError, DXFStructureError

from vv.config import EzdxfConfig
from vv.exceptions import ExtractionError
from vv.models.vector import (
    BlockRefInfo,
    Bounds,
    DimInfo,
    EntityStats,
    LayerInfo,
    Point,
    TextInfo,
)

# 尺寸类型：DXF 规范 dimtype 数值 → 语义名（docs/09 §2.3 extract_dimensions）。
_DIMTYPE_NAMES: dict[int, str] = {
    0: "linear",  # Rotated / Horizontal / Vertical
    1: "linear",  # Aligned
    2: "angular",
    3: "diameter",
    4: "radius",
    5: "angular",
    6: "ordinate",
}

# 提取器遍历的实体类型（非穷尽；实体统计用 dxftype() 全量计数）。
_TEXT_TYPES = ("TEXT", "MTEXT")


class EzdxfAdapter:
    """DXF 读取 + 五类提取器（图层/文字/尺寸/块/实体统计）。"""

    def __init__(self, config: EzdxfConfig | None = None) -> None:
        """初始化。config 为 EzdxfConfig。"""
        self.config = config if config is not None else EzdxfConfig()

    def load(self, dxf_path: Path) -> tuple[Any, bool]:
        """加载 DXF，返回 `(doc, recovered)`。

        优先 `ezdxf.readfile`；损坏（`ezdxf.DXFStructureError` 等）→ 降级
        `ezdxf.recover.readfile` 兜底；仍失败抛 `ExtractionError`（含路径与原因，F2-3）。
        recover 兜底成功时 `recovered=True`，由 Service 强制置 degraded+reason=dxf_recovered（R3）。
        """
        dxf_path = Path(dxf_path)
        try:
            return readfile(str(dxf_path)), False
        except (DXFStructureError, DXFError, OSError) as read_err:
            try:
                doc, _auditor = recover.readfile(str(dxf_path))
                return doc, True
            except Exception as recover_err:
                raise ExtractionError(
                    f"DXF 加载失败：{dxf_path}（readfile: {read_err}; recover: {recover_err}）"
                ) from recover_err

    def extract_layers(self, doc: Any) -> list[LayerInfo]:
        """提取图层 → list[LayerInfo]（ACI→RGB 开关冻锁 entity_count）。"""
        result: list[LayerInfo] = []
        msp = doc.modelspace()
        for layer in doc.layers:
            color_index = int(layer.dxf.color)
            color_rgb: str | None = None
            if color_index not in (0, 256):  # ByBlock/ByLayer 无固定 RGB
                try:
                    r, g, b = ezdxf.colors.aci2rgb(color_index)
                    color_rgb = f"#{r:02X}{g:02X}{b:02X}"
                except Exception:
                    color_rgb = None
            entity_count = 0
            try:
                entity_count = len(msp.query(f'*[layer=="{layer.dxf.name}"]'))
            except Exception:
                entity_count = 0  # 查询失败不阻断（个别图层名含特殊字符时）
            result.append(
                LayerInfo(
                    name=layer.dxf.name,
                    color_index=color_index,
                    color_rgb=color_rgb,
                    is_on=layer.is_on(),
                    is_frozen=layer.is_frozen(),
                    is_locked=layer.is_locked(),
                    entity_count=entity_count,
                )
            )
        return result

    def extract_texts(self, doc: Any) -> list[TextInfo]:
        """提取文字 → list[TextInfo]（TEXT/MTEXT plain_text() 保中文，F3-2）。"""
        result: list[TextInfo] = []
        for entity in doc.modelspace():
            if entity.dxftype() not in _TEXT_TYPES:
                continue
            if entity.dxftype() == "MTEXT":
                content = entity.plain_text()  # 去格式码，保中文
                insert = entity.dxf.insert
                style = entity.dxf.get("style", None)
                height = entity.dxf.get("char_height", None)
            else:  # TEXT
                content = entity.dxf.text
                insert = entity.dxf.insert
                style = entity.dxf.get("style", None)
                height = entity.dxf.get("height", None)
            result.append(
                TextInfo(
                    content=str(content),
                    insert_point=self._to_point(insert),
                    style=style,
                    height=float(height) if height is not None else None,
                    layer=str(entity.dxf.layer),
                    kind=entity.dxftype(),
                )
            )
        return result

    def extract_dimensions(self, doc: Any) -> list[DimInfo]:
        """提取尺寸（核心 F3-3）→ list[DimInfo]。

        measurement = `get_measurement()`（ezdxf 由 DXF 几何重算的精确值，不四舍五入；
        docs/09 §2.1 R4）。ordinate 返回 Vec3，取 x 分量（原点偏移量）。
        """
        result: list[DimInfo] = []
        for entity in doc.modelspace():
            if not isinstance(entity, Dimension):
                continue
            measurement = entity.get_measurement()
            if isinstance(measurement, (int, float)):
                measurement_value = float(measurement)
            else:
                # ordinate: Vec3（x=被测方向偏移）；无长度概念时取 x。
                measurement_value = float(measurement[0]) if len(measurement) > 0 else 0.0

            dim_type = _DIMTYPE_NAMES.get(int(entity.dimtype), "linear")
            def_point = self._to_point(entity.dxf.defpoint)
            ext_points: list[Point] = []
            # 线性/对齐/角度：defpoint2/defpoint3；半径/直径：defpoint4（起点在圆周）。
            for key in ("defpoint2", "defpoint3", "defpoint4"):
                value = entity.dxf.get(key, None)
                if value is not None:
                    ext_points.append(self._to_point(value))

            result.append(
                DimInfo(
                    measurement=measurement_value,
                    dim_text=entity.dxf.get("text", None),
                    dim_type=dim_type,
                    def_point=def_point,
                    ext_line_points=ext_points,
                    layer=str(entity.dxf.layer),
                    handle=str(entity.dxf.handle),
                )
            )
        return result

    def extract_blocks(self, doc: Any) -> list[BlockRefInfo]:
        """提取块引用 → list[BlockRefInfo]（按块名去重+count 聚合 BOM 雏形 F3-4，Q3）。

        每个不同块名一条记录，insert_point/attributes 取首个引用，count=总引用数。
        """
        msp = doc.modelspace()
        refs: dict[str, list[Any]] = {}
        for entity in msp:
            if entity.dxftype() != "INSERT":
                continue
            refs.setdefault(entity.dxf.name, []).append(entity)

        result: list[BlockRefInfo] = []
        for name in sorted(refs):
            refs_list = refs[name]
            first = refs_list[0]
            attribs: dict[str, str] = {}
            try:
                attribs = {a.dxf.tag: str(a.dxf.text) for a in first.attribs}
            except Exception:
                attribs = {}
            result.append(
                BlockRefInfo(
                    name=str(first.dxf.name),
                    insert_point=self._to_point(first.dxf.insert),
                    attributes=attribs,
                    count=len(refs_list),
                    layer=str(first.dxf.layer),
                )
            )
        return result

    def extract_entity_stats(self, doc: Any) -> EntityStats:
        """提取实体统计/包围盒 → EntityStats。

        is_empty 口径（docs/09 §2.3 R6）：modelspace 无任何实体 → is_empty=True（触发 dxf_empty
        降级）；有实体但全为光栅类（IMAGE/HATCH-only）→ is_empty=False 正常输出，counts 如实记录。
        """
        msp = doc.modelspace()
        entities = list(msp)
        counts: dict[str, int] = {}
        for entity in entities:
            dxftype = entity.dxftype()
            counts[dxftype] = counts.get(dxftype, 0) + 1

        is_empty = len(entities) == 0  # IMAGE/HATCH-only 不算 empty（R6）

        bounds: Bounds | None = None
        if entities:
            try:
                extents = ezdxf.bbox.extents(entities)
                bounds = Bounds(
                    min=Point(x=float(extents.extmin.x), y=float(extents.extmin.y), z=float(extents.extmin.z)),
                    max=Point(x=float(extents.extmax.x), y=float(extents.extmax.y), z=float(extents.extmax.z)),
                )
            except Exception:
                bounds = None  # 包围盒计算失败不阻断（个别实体类型不支持时）

        return EntityStats(counts=counts, bounds=bounds, is_empty=is_empty)

    @staticmethod
    def _to_point(value: Any) -> Point:
        """把 ezdxf Vec3/元组转为 Point。"""
        if value is None:
            return Point(x=0.0, y=0.0, z=0.0)
        try:
            return Point(x=float(value[0]), y=float(value[1]), z=float(value[2]) if len(value) > 2 else 0.0)
        except (TypeError, ValueError, IndexError):
            return Point(x=0.0, y=0.0, z=0.0)
