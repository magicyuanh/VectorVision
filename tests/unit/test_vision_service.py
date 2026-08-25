"""VisionService UT（M2 新增，docs/10 §9.2 UT-SVC-07~09）。

断言：编排顺序（ensure DXF → render → extract_annotations → understand）、
部分降级组合（mineru_unavailable / ollama_unavailable 参数化）、双挂 reason
=vision_service_unavailable、渲染失败降级、ODA 不可用致命。
用 Fake 组件（不真连 HTTP/ODA）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from vv.config import ServiceConfig, VisionConfig
from vv.exceptions import OdaNotInstalledError, VisionUnavailableError
from vv.models.report import VisionReport
from vv.models.vision import Answer, TextSpan
from vv.services.vision_service import VisionService


class FakeOda:
    """假 ODA：可配置不可用/转换失败。"""

    def __init__(self, *, available: bool = True, fail: bool = False) -> None:
        self.available = available
        self.fail = fail

    def is_available(self) -> bool:
        return self.available

    def convert(self, *args: object, **kwargs: object) -> list[Path]:
        from vv.exceptions import ConversionError

        if self.fail:
            raise ConversionError("模拟 ODA 转换失败", errors=[{"input": "a.dwg", "error": "产物缺失"}])
        return [Path(kwargs.get("output_dir", ".")) / "a.dxf"]  # type: ignore[arg-type]


class FakeRender:
    """假 RenderAdapter：可配置抛 RenderError / 记录调用。"""

    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[tuple[Path, Path]] = []

    def render(self, dxf_path: Path, *, out_dir: Path, layout: str | None = None) -> Any:
        self.calls.append((dxf_path, out_dir))
        if self.fail:
            from vv.exceptions import RenderError

            raise RenderError(f"模拟渲染失败：{dxf_path}")
        out_dir.mkdir(parents=True, exist_ok=True)
        png = out_dir / "a.png"
        pdf = out_dir / "a.pdf"
        png.write_bytes(b"\x89PNG")
        pdf.write_bytes(b"%PDF")
        return type("RenderResult", (), {"png_path": png, "pdf_path": pdf})()


class FakeVision:
    """假 VisionAdapter：可配置 MinerU/Ollama 挂；记录调用序。"""

    def __init__(self, *, mineru_fail: bool = False, ollama_fail: bool = False) -> None:
        self.mineru_fail = mineru_fail
        self.ollama_fail = ollama_fail
        self.call_order: list[str] = []

    def extract_annotations(self, pdf_path: Path) -> list[TextSpan]:
        self.call_order.append("extract_annotations")
        if self.mineru_fail:
            raise VisionUnavailableError("MinerU 不可达（模拟）")
        return [TextSpan(text="技术要求", page=1, source="vision_ocr")]

    def understand(self, png_path: Path, pdf_path: Path, question: str) -> Answer:
        self.call_order.append("understand")
        if self.ollama_fail:
            raise VisionUnavailableError("Ollama 不可达（模拟）")
        return Answer(
            question=question,
            text="这是一张装配图，标题栏：图号 FL-001。",
            title_block={"图号": "FL-001"},
            model="qwen3-vl:30b",
            latency_ms=123,
        )


@pytest.fixture()
def samples() -> Path:
    return Path(__file__).resolve().parents[1] / "samples" / "generated"


def _service(
    *,
    oda: FakeOda | None = None,
    render: FakeRender | None = None,
    vision: FakeVision | None = None,
) -> VisionService:
    return VisionService(
        oda=oda if oda is not None else FakeOda(),
        render=render if render is not None else FakeRender(),
        vision=vision if vision is not None else FakeVision(),
        config=ServiceConfig(),
        vision_config=VisionConfig(),
    )


def test_analyze_normal_full_output(samples: Path) -> None:
    """正常链路：DXF 直通 → render → 双服务 → VisionReport 全字段。"""
    vision = FakeVision()
    render = FakeRender()
    svc = _service(render=render, vision=vision)
    report = svc.analyze(samples / "mech_part.dxf", dxf_path=samples / "mech_part.dxf")
    assert isinstance(report, VisionReport)
    assert report.degraded.degraded is False
    assert report.answer.text
    assert report.answer.title_block == {"图号": "FL-001"}
    assert len(report.annotations) == 1
    assert report.summary  # answer 首句
    # 编排顺序（UT-SVC-07）：render → extract_annotations → understand
    assert vision.call_order == ["extract_annotations", "understand"]
    assert render.calls  # render 被调用


def test_analyze_orchestration_order(samples: Path) -> None:
    """UT-SVC-07 编排顺序：ensure DXF → render → extract_annotations → understand。"""
    vision = FakeVision()
    render = FakeRender()
    svc = _service(render=render, vision=vision)
    svc.analyze(samples / "mech_part.dxf", dxf_path=samples / "mech_part.dxf")
    assert vision.call_order == ["extract_annotations", "understand"]


@pytest.mark.parametrize(
    ("mineru_fail", "ollama_fail", "expected_reason", "answer_ok", "annotations_ok"),
    [
        (True, False, "mineru_unavailable", True, False),
        (False, True, "ollama_unavailable", False, True),
        (True, True, "vision_service_unavailable", False, False),
    ],
)
def test_partial_degradation_matrix(
    samples: Path,
    mineru_fail: bool,
    ollama_fail: bool,
    expected_reason: str,
    answer_ok: bool,
    annotations_ok: bool,
) -> None:
    """UT-SVC-08/09 降级矩阵参数化（对齐 09 R7 风格）。

    - 仅 MinerU 挂 → reason=mineru_unavailable，answer 仍产出，annotations=[]
    - 仅 Ollama 挂 → reason=ollama_unavailable，annotations 仍产出，answer 缺省
    - 双挂 → reason=vision_service_unavailable，空报告
    """
    vision = FakeVision(mineru_fail=mineru_fail, ollama_fail=ollama_fail)
    svc = _service(vision=vision)
    report = svc.analyze(samples / "mech_part.dxf", dxf_path=samples / "mech_part.dxf")
    assert report.degraded.degraded is True
    assert report.degraded.reason == expected_reason
    assert report.degraded.detail  # 非空（异常摘要）
    assert report.degraded.fallback_mode is None  # M2 部分降级 fallback_mode=None（docs/10 §1.5）
    if answer_ok:
        assert report.answer.text, "MinerU 挂时 answer 应仍产出"
    else:
        assert report.answer.text == "", "Ollama 挂时 answer 缺省"
    if annotations_ok:
        assert report.annotations, "Ollama 挂时 annotations 应仍产出"
    else:
        assert report.annotations == [], "MinerU 挂时 annotations 空"


def test_render_failed_degrades(samples: Path) -> None:
    """渲染失败 → degraded=True + reason=render_failed 不抛。"""
    svc = _service(render=FakeRender(fail=True))
    report = svc.analyze(samples / "mech_part.dxf", dxf_path=samples / "mech_part.dxf")
    assert report.degraded.degraded is True
    assert report.degraded.reason == "render_failed"
    assert report.degraded.detail


def test_oda_unavailable_raises(samples: Path) -> None:
    """ODA 不可用且无 dxf_path → 抛 OdaNotInstalledError（致命，同 VectorService 对称）。"""
    svc = _service(oda=FakeOda(available=False))
    with pytest.raises(OdaNotInstalledError):
        svc.analyze(samples / "a.dwg")


def test_oda_convert_failed_degrades(samples: Path) -> None:
    """ODA 转换失败 → degraded=True + reason=dxf_convert_failed（不抛）。"""
    svc = _service(oda=FakeOda(fail=True))
    report = svc.analyze(samples / "a.dwg")
    assert report.degraded.degraded is True
    assert report.degraded.reason == "dxf_convert_failed"
    assert report.degraded.detail


def test_dxf_path_direct_skips_oda(samples: Path) -> None:
    """dxf_path 显式 → 直通跳过 ODA（ODA 不可用也不致命）。"""
    svc = _service(oda=FakeOda(available=False))
    report = svc.analyze(samples / "mech_part.dxf", dxf_path=samples / "mech_part.dxf")
    assert report.degraded.degraded is False


def test_vision_report_camelcase_serialization(samples: Path) -> None:
    """VisionReport JSON：camelCase 键（titleBlock/latencyMs/annotations）。"""
    svc = _service()
    report = svc.analyze(samples / "mech_part.dxf", dxf_path=samples / "mech_part.dxf")
    raw = report.model_dump_json(by_alias=True, indent=2)
    assert '"titleBlock"' in raw
    assert '"latencyMs"' in raw
    assert '"annotations"' in raw
    assert '"summary"' in raw
    assert "title_block" not in raw
    assert "latency_ms" not in raw


@pytest.mark.parametrize(
    ("answer_text", "expect_nonempty", "expect_substr"),
    [
        # 纯 JSON 回答 → 字段组合摘要，非 1 字符（C-3，UT-SVC-10）
        ('{"drawingType": "零件图", "title": "法兰盘", "材料": "Q235"}', True, "零件图"),
        ('{"图名": "压力机总装图", "图号": "FL-001"}', True, "压力机总装图"),
        # JSON 但无可用字段 → 占位文案（非空，不退化 1 字符）
        ('{"ok": true, "data": []}', True, "模型返回 JSON"),
        # 非 JSON → 首句截断（M2 行为保持）
        ("这是一张装配图，标题栏：图号 FL-001。", True, "这是一张装配图"),
        # 空串 → 空
        ("", False, ""),
    ],
)
def test_ut_svc_10_summary_json_aware(
    answer_text: str, expect_nonempty: bool, expect_substr: str
) -> None:
    """UT-SVC-10 summary JSON 感知（docs/11 D-M23/C-3）。

    纯 JSON 回答 → 从 title/drawingType/图名/材料等字段组合摘要（≤200 字），
    非 1 字符；非 JSON → 首句截断（M2 行为保持）；纯 JSON 无字段 → 占位文案。
    """
    summary = VisionService._make_summary(answer_text)
    if expect_nonempty:
        assert summary, "summary 不应为空"
        assert len(summary) > 1, "summary 不应退化为 1 字符"
        assert expect_substr in summary
        assert len(summary) <= 200
    else:
        assert summary == ""
