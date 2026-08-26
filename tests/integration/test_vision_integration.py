"""集成测试包（M2 新增，docs/10 §5 T04 IT-09/10）。

Fake 管线：用假 RenderAdapter/VisionAdapter 走 CLI --mode vision 端到端
（不真连 HTTP/ODA），断言 JSON 产物与降级标记。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner

from vv.cli import main

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "samples" / "generated"


class FakeOda:
    """假 ODA：is_available True；convert 返回假产物（IT 不真连）。"""

    def is_available(self) -> bool:
        return True

    def convert(self, *args: object, **kwargs: object) -> list[Path]:
        out = Path(kwargs.get("output_dir", "."))  # type: ignore[arg-type]
        out.mkdir(parents=True, exist_ok=True)
        p = out / "a.dxf"
        p.write_bytes(b"\x00")  # 不会被渲染（FakeRender 不读内容）
        return [p]


class FakeRender:
    """假 RenderAdapter：产出假 PNG/PDF（不真渲染）。"""

    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail

    def render(self, dxf_path: Path, *, out_dir: Path, layout: str | None = None) -> Any:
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
    """假 VisionAdapter：默认正常；可配置全挂。"""

    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail

    def extract_annotations(self, pdf_path: Path) -> list[Any]:
        if self.fail:
            from vv.exceptions import VisionUnavailableError

            raise VisionUnavailableError("MinerU 不可达（模拟）")
        from vv.models.vision import TextSpan

        return [TextSpan(text="技术要求", page=1, source="vision_ocr")]

    def understand(self, png_path: Path, pdf_path: Path, question: str) -> Any:
        if self.fail:
            from vv.exceptions import VisionUnavailableError

            raise VisionUnavailableError("Ollama 不可达（模拟）")
        from vv.models.vision import Answer

        return Answer(
            question=question,
            text="这是一张装配图，标题栏：图号 FL-001。",
            title_block={"图号": "FL-001"},
            model="qwen3-vl:30b",
            latency_ms=100,
        )


@pytest.fixture()
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture()
def patch_adapters(monkeypatch: pytest.MonkeyPatch) -> tuple[FakeOda, FakeRender, FakeVision]:
    """把 CLI 内部构造的 Adapter 替换为 Fake（monkeypatch 类方法）。"""
    oda = FakeOda()
    render = FakeRender()
    vision = FakeVision()

    def fake_oda() -> FakeOda:
        return oda

    def fake_render() -> FakeRender:
        return render

    def fake_vision() -> FakeVision:
        return vision

    monkeypatch.setattr("vv.adapters.oda_bridge.OdaConverterAdapter", fake_oda)
    monkeypatch.setattr("vv.adapters.render_adapter.RenderAdapter", fake_render)
    monkeypatch.setattr("vv.adapters.vision_adapter.VisionAdapter", fake_vision)
    return oda, render, vision


def test_it_09_vision_mode_fake_pipeline(
    runner: CliRunner, tmp_path: Path, patch_adapters: tuple[FakeOda, FakeRender, FakeVision]
) -> None:
    """IT-09 Fake 管线 vision 模式：仅 A 路；DrawingReport 顶层（D-M17）。

    M3 修订：vision 单路 → DrawingReport（vision 有值、vector/fusion=null）。
    """
    out = tmp_path / "out.json"
    result = runner.invoke(
        main,
        ["analyze", str(SAMPLES_DIR / "mech_part.dxf"), "--mode", "vision", "--output", str(out)],
    )
    assert result.exit_code == 0, result.output
    data = json.loads(out.read_text(encoding="utf-8"))
    # DrawingReport 顶层键（docs/11 §1.4 + P1 Q4A schemaVersion 2.1.0）
    assert data["schemaVersion"] == "2.1.0"
    assert data["mode"] == "vision"
    assert data["vision"]["summary"]
    assert data["vision"]["answer"]["titleBlock"] == {"图号": "FL-001"}
    assert data["vision"]["annotations"][0]["source"] == "vision_ocr"
    assert data["vision"]["degraded"]["degraded"] is False
    assert data["vector"] is None
    assert data["fusion"] is None
    # camelCase 无 snake_case 泄漏
    text = out.read_text(encoding="utf-8")
    assert "title_block" not in text
    assert "latency_ms" not in text
    assert "drawing_type" not in text


def test_it_10_vision_mode_degraded(
    runner: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """IT-10 Fake 管线视觉降级：视觉服务挂 → 顶层 degraded 标记 + 退出码 0（非致命，D-M24）。"""
    oda = FakeOda()
    render = FakeRender()
    vision = FakeVision(fail=True)

    monkeypatch.setattr("vv.adapters.oda_bridge.OdaConverterAdapter", lambda: oda)
    monkeypatch.setattr("vv.adapters.render_adapter.RenderAdapter", lambda: render)
    monkeypatch.setattr("vv.adapters.vision_adapter.VisionAdapter", lambda: vision)

    out = tmp_path / "out.json"
    result = runner.invoke(
        main,
        ["analyze", str(SAMPLES_DIR / "mech_part.dxf"), "--mode", "vision", "--output", str(out)],
    )
    assert result.exit_code == 0, result.output  # 非致命：JSON 含降级标记（单路降级 → 0）
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["degraded"]["degraded"] is True
    assert data["degraded"]["reason"] == "vision_service_unavailable"
