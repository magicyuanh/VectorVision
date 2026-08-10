"""数据模型 UT（T02 / docs/09 T05）。

断言：pydantic 字段与 05 §4.3 对齐（camelCase alias 生效）+ 序列化 JSON 字段名与 05 §8.3 一致。
"""

from __future__ import annotations

from vv.models.common import DegradationInfo, FileMeta
from vv.models.report import VectorReport
from vv.models.vector import (
    BlockRefInfo,
    Bounds,
    DimInfo,
    EntityStats,
    LayerInfo,
    Point,
    TextInfo,
)


def test_point_defaults() -> None:
    p = Point(x=1.5, y=-2.0)
    assert p.x == 1.5
    assert p.y == -2.0
    assert p.z == 0.0
    assert p.model_dump(by_alias=True) == {"x": 1.5, "y": -2.0, "z": 0.0}


def test_bounds_alias() -> None:
    b = Bounds(min=Point(x=0, y=0), max=Point(x=10, y=10))
    assert b.model_dump(by_alias=True) == {
        "min": {"x": 0.0, "y": 0.0, "z": 0.0},
        "max": {"x": 10.0, "y": 10.0, "z": 0.0},
    }


def test_layer_info_alias() -> None:
    layer = LayerInfo(
        name="尺寸",
        color_index=1,
        color_rgb="#FF0000",
        is_on=True,
        is_frozen=False,
        is_locked=True,
        entity_count=3,
    )
    dumped = layer.model_dump(by_alias=True)
    assert dumped["colorIndex"] == 1
    assert dumped["colorRgb"] == "#FF0000"
    assert dumped["isOn"] is True
    assert dumped["isFrozen"] is False
    assert dumped["isLocked"] is True
    assert dumped["entityCount"] == 3


def test_text_info_alias() -> None:
    t = TextInfo(
        content="压力机 总装图",
        insert_point=Point(x=1, y=2),
        style="STANDARD",
        height=5.0,
        layer="标题栏",
        kind="TEXT",
    )
    dumped = t.model_dump(by_alias=True)
    assert dumped["insertPoint"] == {"x": 1.0, "y": 2.0, "z": 0.0}
    assert dumped["kind"] == "TEXT"


def test_dim_info_alias_and_measurement_precision() -> None:
    """measurement 不四舍五入：67.000000001 应原样保留（docs/09 §2.1 R4）。"""
    d = DimInfo(
        measurement=67.000000001,
        dim_text="<>",
        dim_type="linear",
        def_point=Point(x=0, y=-10),
        ext_line_points=[Point(x=0, y=0), Point(x=67, y=0)],
        layer="尺寸",
        handle="8F",
    )
    dumped = d.model_dump(by_alias=True)
    assert dumped["measurement"] == 67.000000001  # 精确值原样
    assert dumped["dimText"] == "<>"
    assert dumped["dimType"] == "linear"
    assert dumped["defPoint"] == {"x": 0.0, "y": -10.0, "z": 0.0}
    assert len(dumped["extLinePoints"]) == 2
    assert dumped["handle"] == "8F"


def test_block_ref_info_alias() -> None:
    b = BlockRefInfo(
        name="BOLT_M8",
        insert_point=Point(x=10, y=0),
        attributes={"PART_NO": "P-1"},
        count=3,
        layer="装配",
    )
    dumped = b.model_dump(by_alias=True)
    assert dumped["insertPoint"] == {"x": 10.0, "y": 0.0, "z": 0.0}
    assert dumped["attributes"] == {"PART_NO": "P-1"}
    assert dumped["count"] == 3


def test_entity_stats_alias() -> None:
    e = EntityStats(counts={"LINE": 5, "DIMENSION": 1}, bounds=None, is_empty=False)
    dumped = e.model_dump(by_alias=True)
    assert dumped["counts"] == {"LINE": 5, "DIMENSION": 1}
    assert dumped["bounds"] is None
    assert dumped["isEmpty"] is False


def test_vector_report_serialization_camelcase() -> None:
    """VectorReport JSON 序列化：camelCase + schemaVersion 顶层（05 §8.3 对齐）。"""
    report = VectorReport(
        dimensions=[
            DimInfo(
                measurement=67.0,
                dim_text="<>",
                dim_type="linear",
                def_point=Point(x=0, y=0),
                layer="尺寸",
                handle="AB",
            )
        ],
        entity_stats=EntityStats(counts={"LINE": 2}, is_empty=False),
    )
    raw = report.model_dump_json(by_alias=True)
    assert '"dimText"' in raw
    assert '"dimType"' in raw
    assert '"entityStats"' in raw
    assert '"isEmpty"' in raw
    assert '"degraded"' in raw
    # snake_case 不泄漏
    assert "dim_text" not in raw
    assert "entity_stats" not in raw
    assert "is_empty" not in raw


def test_degradation_info_alias() -> None:
    d = DegradationInfo(degraded=True, reason="dxf_empty", detail="无实体", fallback_mode="vision_only")
    dumped = d.model_dump(by_alias=True)
    assert dumped["fallbackMode"] == "vision_only"
    assert dumped["reason"] == "dxf_empty"


def test_file_meta_alias() -> None:
    m = FileMeta(file="a.dwg", mtime="2026-08-10T00:00:00Z", size_bytes=100, sha256=None)
    dumped = m.model_dump(by_alias=True)
    assert dumped["absolutePath"] is None
    assert dumped["sizeBytes"] == 100
