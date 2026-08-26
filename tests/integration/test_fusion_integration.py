"""M3 集成测试（docs/11 §9.2 IT-11/12）。

Fake 管线端到端：FusionService（Fake VectorService/VisionService）→ DrawingReport
JSON 落盘（IT-11 auto 三块 + manifest 结构）；双路降级 DrawingReport + 退出码 1 语义
（IT-12：CLI 层退出码矩阵在 test_cli_analyze.py 覆盖，这里断言 DrawingReport 聚合）。
不真连 HTTP/ODA。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from vv.config import FusionConfig
from vv.models.report import DrawingReport
from vv.models.vector import DimInfo, Point
from vv.models.vision import Answer, TextSpan
from vv.services.fusion_service import FusionService

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "samples" / "generated"


class FakeVectorService:
    """假 VectorService（IT 不真连）。"""

    def __init__(self, dimensions: list[DimInfo] | None = None, *, degraded: bool = False) -> None:
        self.dimensions = dimensions if dimensions is not None else []
        self.degraded = degraded

    def analyze(self, dwg_path: Path, *, dxf_path: Path | None = None):
        report = __import__("vv.models.report", fromlist=["VectorReport"]).VectorReport(
            dimensions=self.dimensions
        )
        if self.degraded:
            report.degraded.degraded = True
            report.degraded.reason = "dxf_empty"
            report.degraded.detail = "模拟矢量路降级"
        return report


class FakeVisionService:
    """假 VisionService（IT 不真连）。"""

    def __init__(
        self,
        annotations: list[TextSpan] | None = None,
        answer_text: str = "这是一张零件图",
        *,
        degraded: bool = False,
    ) -> None:
        self.annotations = annotations if annotations is not None else []
        self.answer_text = answer_text
        self.degraded = degraded

    def analyze(self, dwg_path: Path, *, dxf_path: Path | None = None):
        report = __import__("vv.models.report", fromlist=["VisionReport"]).VisionReport(
            annotations=self.annotations,
            answer=Answer(text=self.answer_text),
        )
        if self.degraded:
            report.degraded.degraded = True
            report.degraded.reason = "mineru_unavailable"
            report.degraded.detail = "模拟视觉路降级"
        return report


def _dim(measurement: float, handle: str) -> DimInfo:
    return DimInfo(
        measurement=measurement,
        dim_type="linear",
        def_point=Point(x=0, y=0),
        layer="尺寸",
        handle=handle,
    )


def _ocr(text: str) -> TextSpan:
    return TextSpan(text=text, page=1, source="vision_ocr")


def _dwg() -> Path:
    return SAMPLES_DIR / "mech_part.dxf"


def test_it_11_auto_end_to_end_json(tmp_path: Path) -> None:
    """IT-11 Fake 管线 auto 端到端：DrawingReport JSON 落盘；三块 + manifest 结构正确。

    P1（docs/13）：断言补 coverage/verdict 字段（schemaVersion=2.1.0、summary.coverage、
    confidence.verdict=consistent）。
    """
    svc = FusionService(
        vision=FakeVisionService(annotations=[_ocr("67"), _ocr("30")], answer_text="零件图"),
        vector=FakeVectorService(dimensions=[_dim(67.0, "A1"), _dim(30.0, "A2")]),
        config=FusionConfig(),
    )
    report = svc.analyze(_dwg(), mode="auto", output_dir=tmp_path)
    assert isinstance(report, DrawingReport)
    assert report.schema_version == "2.1.0"
    assert report.fusion is not None
    assert report.fusion.summary.matched == 2
    assert report.fusion.summary.coverage == pytest.approx(1.0)
    assert report.fusion.confidence.verdict == "consistent"
    assert report.fusion.cross_check == []
    assert report.drawing_type == "零件图"

    out = tmp_path / "report.json"
    out.write_text(report.model_dump_json(by_alias=True, indent=2), encoding="utf-8", newline="\n")
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["schemaVersion"] == "2.1.0"
    assert data["mode"] == "auto"
    assert data["vision"]["annotations"][0]["source"] == "vision_ocr"
    assert data["vector"]["dimensions"][0]["measurement"] == 67.0
    assert data["fusion"]["summary"]["matched"] == 2
    assert data["fusion"]["summary"]["coverage"] == pytest.approx(1.0)
    assert data["fusion"]["confidence"]["verdict"] == "consistent"
    assert data["manifest"]["artifacts"]
    assert data["drawingType"] == "零件图"
    assert data["meta"]["file"]  # 相对路径
    assert data["meta"]["sha256"]


def test_it_12_dual_degraded_report() -> None:
    """IT-12 双路降级：DrawingReport 双降级标记 + fusion.notes 注明 + 置信度中性 + verdict=unverifiable。"""
    svc = FusionService(
        vision=FakeVisionService(degraded=True),
        vector=FakeVectorService(degraded=True),
        config=FusionConfig(),
    )
    report = svc.analyze(_dwg(), mode="auto")
    assert report.degraded.degraded is True
    assert report.degraded.fallback_mode is None
    assert report.fusion is not None
    assert any("双路均降级" in n for n in report.fusion.notes)
    assert report.fusion.confidence.overall == 0.5
    assert report.fusion.confidence.verdict == "unverifiable"  # P1 D-P3
    assert report.fusion.summary.coverage is None  # P1 D-P2：无配对 → null
    assert report.fusion.cross_check == []


def test_it_11b_vision_single_route_json(tmp_path: Path) -> None:
    """IT-11 补充：单路 vision → DrawingReport（vector/fusion=null）。"""
    svc = FusionService(
        vision=FakeVisionService(annotations=[_ocr("67")], answer_text="零件图"),
        vector=FakeVectorService(dimensions=[_dim(67.0, "A1")]),
        config=FusionConfig(),
    )
    report = svc.analyze(_dwg(), mode="vision", output_dir=tmp_path)
    assert report.mode == "vision"
    assert report.vision is not None
    assert report.vector is None
    assert report.fusion is None
    data = json.loads(report.model_dump_json(by_alias=True))
    assert data["vector"] is None
    assert data["fusion"] is None
