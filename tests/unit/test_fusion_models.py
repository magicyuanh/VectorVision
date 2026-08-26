"""融合模型 UT（M3 新增，docs/11 §2.1 / §9.2 UT-FS 基础设施部分）。

断言：DrawingReport/Manifest/FusionResult/Confidence/CrossCheckItem/
CrossCheckSummary 字段齐全；camelCase 序列化（schemaVersion/crossCheck/
visionValue/vectorValue/generatedAt/drawingType）；null 不省略键（O8）；
单路模式 vision/vector/fusion 可置 None。
"""

from __future__ import annotations

import json

import pytest

from vv.constants import SCHEMA_VERSION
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


def _file_meta() -> FileMeta:
    return FileMeta(
        file="samples/mech_part.dxf",
        mtime="2026-08-25T00:00:00Z",
        size_bytes=1024,
        sha256="abc123",
    )


def test_confidence_defaults() -> None:
    """Confidence 默认值：overall=0.5 中性、level=medium、verdict=unverifiable（docs/13 D-P3）。"""
    c = Confidence()
    assert c.overall == 0.5
    assert c.level == "medium"
    assert c.basis == ""
    assert c.verdict == "unverifiable"


def test_cross_check_item_defaults_and_alias() -> None:
    """CrossCheckItem 默认值 + camelCase（visionValue/vectorValue/delta）。"""
    item = CrossCheckItem(
        key="dim:handle=1A2B",
        vision_value="12.5",
        vector_value=12.8,
        delta=-0.3,
        status="needs_review",
        message="视觉 OCR 读数 12.5 与 DXF 精确值 12.8 不一致，差 -0.3，请人工复核",
    )
    dumped = item.model_dump(by_alias=True)
    assert dumped["type"] == "dimension_value"
    assert dumped["key"] == "dim:handle=1A2B"
    assert dumped["visionValue"] == "12.5"
    assert dumped["vectorValue"] == 12.8
    assert dumped["delta"] == -0.3
    assert dumped["status"] == "needs_review"
    assert dumped["message"]
    # snake_case 不泄漏
    raw = item.model_dump_json(by_alias=True)
    assert "vision_value" not in raw
    assert "vector_value" not in raw


def test_cross_check_item_null_not_omitted() -> None:
    """O8：单侧缺失时 visionValue/vectorValue/delta 输出 null 不省略键。"""
    item = CrossCheckItem(key="ocr:0", status="vision_only", vector_value=None)
    raw = item.model_dump_json(by_alias=True)
    data = json.loads(raw)
    assert "visionValue" in data and data["visionValue"] is None
    assert "vectorValue" in data and data["vectorValue"] is None
    assert "delta" in data and data["delta"] is None


def test_cross_check_summary_fields() -> None:
    """CrossCheckSummary 三态字段齐全（docs/11 D-M15）+ coverage 派生（docs/13 D-P2）。"""
    s = CrossCheckSummary(matched=5, missing=2, conflict=1, total=8)
    assert s.matched == 5
    assert s.missing == 2
    assert s.conflict == 1
    assert s.total == 8
    # coverage = (matched+conflict)/total（P1 新增）
    assert s.coverage == pytest.approx(6 / 8)
    # 默认零值：total=0 → coverage=null（Q2A）
    s2 = CrossCheckSummary()
    assert (s2.matched, s2.missing, s2.conflict, s2.total) == (0, 0, 0, 0)
    assert s2.coverage is None


def test_cross_check_summary_coverage_formula() -> None:
    """coverage 口径（docs/13 §8 第 2 条）：(matched+conflict)/total；total=0 → None。

    压力机整机形态：matched=0/missing=16/conflict=2 → coverage=2/18≈0.111。
    """
    s = CrossCheckSummary(matched=0, missing=16, conflict=2)
    assert s.total == 18
    assert s.coverage == pytest.approx(2 / 18)
    # 全配对形态：matched=6/missing=2/conflict=2 → coverage=8/10=0.8
    s2 = CrossCheckSummary(matched=6, missing=2, conflict=2)
    assert s2.total == 10
    assert s2.coverage == pytest.approx(0.8)


def test_cross_check_summary_coverage_null_serialized() -> None:
    """O8：total=0 时 coverage 输出 null 不省略键（docs/13 §7.2 UT-FS-33）。"""
    s = CrossCheckSummary()
    raw = s.model_dump_json(by_alias=True)
    data = json.loads(raw)
    assert "coverage" in data and data["coverage"] is None
    assert "total" in data and data["total"] == 0


def test_confidence_verdict_serialized() -> None:
    """verdict camelCase 序列化：verdict 键始终输出（O8 不省略）。"""
    c = Confidence(overall=0.5, level="low", basis="b", verdict="conflicted")
    dumped = c.model_dump(by_alias=True)
    assert dumped["verdict"] == "conflicted"
    raw = c.model_dump_json(by_alias=True)
    data = json.loads(raw)
    assert "verdict" in data and data["verdict"] == "conflicted"
    # 默认 unverifiable 同样输出
    default = json.loads(Confidence().model_dump_json(by_alias=True))
    assert "verdict" in default and default["verdict"] == "unverifiable"


def test_fusion_result_alias_and_summary() -> None:
    """FusionResult：crossCheck 别名 + summary 嵌套。"""
    result = FusionResult(
        confidence=Confidence(overall=0.83, level="high", basis="5 一致 1 冲突"),
        cross_check=[CrossCheckItem(key="dim:handle=AB", vision_value="12.5", vector_value=12.8)],
        summary=CrossCheckSummary(matched=5, missing=0, conflict=1, total=6),
        notes=["5 项尺寸数值交叉一致"],
    )
    dumped = result.model_dump(by_alias=True)
    assert dumped["confidence"]["overall"] == 0.83
    assert dumped["crossCheck"][0]["key"] == "dim:handle=AB"
    assert dumped["summary"]["matched"] == 5
    assert dumped["notes"] == ["5 项尺寸数值交叉一致"]
    raw = result.model_dump_json(by_alias=True)
    assert "cross_check" not in raw
    assert '"crossCheck"' in raw
    # null 不省略键：默认 FusionResult 的 crossCheck 输出空数组、confidence 输出对象
    default_raw = FusionResult().model_dump_json(by_alias=True)
    assert '"crossCheck":[]' in default_raw
    assert '"confidence":{' in default_raw


def test_manifest_alias_and_schema_version() -> None:
    """Manifest：schemaVersion=SCHEMA_VERSION + generatedAt 别名。"""
    m = Manifest(
        generated_at="2026-08-25T00:00:00Z",
        artifacts=[
            Artifact(kind="vector_report", source="vector", count=6),
            Artifact(kind="vision_answer", source="vision", note="qwen3-vl:30b"),
        ],
    )
    dumped = m.model_dump(by_alias=True)
    assert dumped["schemaVersion"] == SCHEMA_VERSION == "2.1.0"
    assert dumped["generatedAt"] == "2026-08-25T00:00:00Z"
    assert dumped["artifacts"][0]["count"] == 6
    assert dumped["artifacts"][1]["note"] == "qwen3-vl:30b"
    raw = m.model_dump_json(by_alias=True)
    assert "generated_at" not in raw
    assert "schema_version" not in raw


def test_drawing_report_full_structure() -> None:
    """DrawingReport 顶层结构（UT-FS-10）：schemaVersion/meta/mode/manifest/
    degraded/drawingType/vision/vector/fusion 齐全；camelCase。"""
    report = DrawingReport(
        meta=_file_meta(),
        mode="auto",
        degraded=DegradationInfo(degraded=False),
        drawing_type="零件图",
        vision=VisionReport(summary="这是一张零件图"),
        vector=VectorReport(),
        fusion=FusionResult(),
    )
    raw = report.model_dump_json(by_alias=True, indent=2)
    data = json.loads(raw)
    # 顶层键齐全（camelCase）
    for key in (
        "schemaVersion",
        "meta",
        "mode",
        "manifest",
        "degraded",
        "drawingType",
        "vision",
        "vector",
        "fusion",
    ):
        assert key in data, f"顶层键缺失: {key}"
    assert data["schemaVersion"] == "2.1.0"
    assert data["mode"] == "auto"
    assert data["drawingType"] == "零件图"
    assert data["vision"]["summary"] == "这是一张零件图"
    # snake_case 不泄漏
    assert "schema_version" not in raw
    assert "drawing_type" not in raw


def test_drawing_report_single_mode_nulls() -> None:
    """单路模式：vision/vector 可置 None、fusion 可置 None（docs/11 D-M17）。"""
    report = DrawingReport(
        meta=_file_meta(),
        mode="vision",
        vision=VisionReport(),
        vector=None,
        fusion=None,
    )
    data = json.loads(report.model_dump_json(by_alias=True))
    assert data["vision"] is not None
    assert data["vector"] is None
    assert data["fusion"] is None
    # null 不省略键（O8）
    assert "vector" in data
    assert "fusion" in data

    report2 = DrawingReport(meta=_file_meta(), mode="vector", vector=VectorReport())
    data2 = json.loads(report2.model_dump_json(by_alias=True))
    assert data2["vector"] is not None
    assert data2["vision"] is None
    assert data2["fusion"] is None


def test_drawing_report_degraded_default() -> None:
    """DrawingReport.degraded 默认：degraded=false + fallbackMode null（O8 不省略键）。"""
    report = DrawingReport(meta=_file_meta(), mode="auto")
    data = json.loads(report.model_dump_json(by_alias=True))
    degraded = data["degraded"]
    assert degraded["degraded"] is False
    assert degraded["reason"] is None
    assert degraded["detail"] is None
    assert degraded["fallbackMode"] is None
    # drawingType 默认 "unknown"（C-2 兜底，D-M23）
    assert data["drawingType"] == "unknown"
