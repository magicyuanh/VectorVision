"""CLI analyze --output UT（M1 增量 + M3 修订，docs/09 §5 输出规范 / docs/11 §1.4 D-M17）。

M3 修订（docs/11 D-M18/D-M24）：所有模式统一输出 DrawingReport 顶层——
`schemaVersion/meta/mode/manifest/degraded/drawingType/vision/vector/fusion`；
auto/fusion 双路融合，vision/vector 单路（对应块有值、另一块 + fusion=null）。
退出码：正常/单路降级 → 0；auto/fusion 双路均降级 → 1；ODA 不可用 → 2。
用自产 DXF 样本测 CLI 链路（不真连，ODA 不参与）。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from vv.cli import main

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "samples" / "generated"


@pytest.fixture(scope="module", autouse=True)
def _ensure_samples() -> None:
    """确保程序化样本已生成（make_samples.py）。"""
    if not SAMPLES_DIR.is_dir() or not list(SAMPLES_DIR.glob("*.dxf")):
        subprocess.run(
            [
                sys.executable,
                str(Path(__file__).resolve().parents[1] / "samples" / "make_samples.py"),
            ],
            check=True,
        )


@pytest.fixture(autouse=True)
def _fast_vision_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """CLI UT 不真连视觉服务 + 临时目录指到 tmp_path（避免沙箱 stdout 噪音）。

    M3 起 auto 模式双路并行，视觉路若真连 MinerU/Ollama 会阻塞分钟级。
    这里替换为 Fake：extract_annotations 快速失败（视觉路降级）或快速成功，
    使 CLI 链路测试秒级完成且确定性（真连留给 smoke/QA）。

    同时把 %LOCALAPPDATA% 指到 tmp_path：vv Service 临时目录默认在
    %LOCALAPPDATA%\\VectorVision\\tmp\\run-*（工作区外 AppData），本机沙箱对
    该路径的 rmtree 会打印 [safe-delete] 噪音到 stdout，污染 CLI stdout 纯净
    断言（docs/06 §2.4）；指到 tmp_path（系统 Temp 下）后删除不再被拦截。
    """

    class _FakeRender:
        def render(self, dxf_path: Path, *, out_dir: Path, layout: str | None = None):
            out_dir.mkdir(parents=True, exist_ok=True)
            png = out_dir / "a.png"
            pdf = out_dir / "a.pdf"
            png.write_bytes(b"\x89PNG")
            pdf.write_bytes(b"%PDF")
            return type("RenderResult", (), {"png_path": png, "pdf_path": pdf})()

    class _FakeVision:
        def extract_annotations(self, pdf_path: Path):
            from vv.exceptions import VisionUnavailableError

            raise VisionUnavailableError("MinerU 不可达（CLI UT Fake，快速降级）")

        def understand(self, png_path: Path, pdf_path: Path, question: str):
            from vv.exceptions import VisionUnavailableError

            raise VisionUnavailableError("Ollama 不可达（CLI UT Fake，快速降级）")

    monkeypatch.setattr("vv.adapters.render_adapter.RenderAdapter", _FakeRender)
    monkeypatch.setattr("vv.adapters.vision_adapter.VisionAdapter", _FakeVision)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))


@pytest.fixture()
def runner() -> CliRunner:
    return CliRunner()


def _assert_utf8_no_bom(path: Path) -> None:
    """UTF-8 无 BOM 断言（docs/09 §5 第 1 条）。"""
    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")


def _top_level_keys(data: dict) -> None:
    """DrawingReport 顶层键齐全（docs/11 §1.4 D-M17/D-M20）。"""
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


def test_analyze_output_writes_json_file(runner: CliRunner, tmp_path: Path) -> None:
    """--output 落盘：文件存在 + 合法 JSON + camelCase 键 + DrawingReport 顶层。"""
    out = tmp_path / "out.json"
    result = runner.invoke(
        main, ["analyze", str(SAMPLES_DIR / "mech_part.dxf"), "--output", str(out)]
    )
    assert result.exit_code == 0, result.output
    assert out.is_file()
    data = json.loads(out.read_text(encoding="utf-8"))
    _top_level_keys(data)
    assert data["schemaVersion"] == "2.0.0"
    assert data["mode"] == "auto"
    # 双路融合：auto 默认（FusionService 内 VectorService 真连自产 DXF）
    assert data["vector"]["entityStats"] is not None
    assert "isEmpty" in data["vector"]["entityStats"]
    assert "dimText" in data["vector"]["dimensions"][0]
    assert data["fusion"] is not None
    assert data["vision"] is not None
    # snake_case 不泄漏
    assert "entity_stats" not in out.read_text(encoding="utf-8")
    assert "drawing_type" not in out.read_text(encoding="utf-8")
    # stdout 打印产物路径（docs/06 §2.4）
    assert str(out) in result.output


def test_analyze_output_utf8_chinese(runner: CliRunner, tmp_path: Path) -> None:
    """落盘 JSON 中文正常（ensure_ascii=False）+ UTF-8 无 BOM。"""
    out = tmp_path / "out.json"
    result = runner.invoke(
        main, ["analyze", str(SAMPLES_DIR / "chinese_annot.dxf"), "--output", str(out)]
    )
    assert result.exit_code == 0, result.output
    _assert_utf8_no_bom(out)
    text = out.read_text(encoding="utf-8")
    assert "压力机 总装图" in text  # 中文原文，无 \uXXXX
    assert "技术要求" in text


def test_analyze_output_creates_parent_dir(runner: CliRunner, tmp_path: Path) -> None:
    """输出目录不存在 → 自动创建。"""
    out = tmp_path / "nested" / "deep" / "out.json"
    result = runner.invoke(
        main, ["analyze", str(SAMPLES_DIR / "mech_part.dxf"), "--output", str(out)]
    )
    assert result.exit_code == 0, result.output
    assert out.is_file()
    data = json.loads(out.read_text(encoding="utf-8"))
    _top_level_keys(data)


def test_analyze_output_indent_and_lf(runner: CliRunner, tmp_path: Path) -> None:
    """落盘格式：indent=2 + LF 换行（docs/09 §5 第 7 条）。"""
    out = tmp_path / "out.json"
    result = runner.invoke(
        main, ["analyze", str(SAMPLES_DIR / "mech_part.dxf"), "--output", str(out)]
    )
    assert result.exit_code == 0, result.output
    text = out.read_text(encoding="utf-8")
    assert '"vector": {' in text  # indent=2（顶层键后跟空格 + 换行）
    assert "\r\n" not in text  # LF 而非 CRLF
    assert text.endswith("\n")


def test_analyze_quiet_only_prints_path(runner: CliRunner, tmp_path: Path) -> None:
    """--quiet 时 stdout 仅输出产物路径（供脚本取路径，docs/06 §2.4）。"""
    out = tmp_path / "out.json"
    result = runner.invoke(
        main, ["analyze", str(SAMPLES_DIR / "mech_part.dxf"), "--output", str(out), "--quiet"]
    )
    assert result.exit_code == 0, result.output
    assert result.output.strip() == str(out)
    assert "[ok]" not in result.output
    assert out.is_file()


def test_analyze_without_output_prints_json_stdout(runner: CliRunner) -> None:
    """无 --output → DrawingReport JSON 输出到 stdout（D-M17 顶层）。"""
    result = runner.invoke(main, ["analyze", str(SAMPLES_DIR / "mech_part.dxf")])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    _top_level_keys(data)
    assert data["schemaVersion"] == "2.0.0"


def test_analyze_output_overwrites_existing(runner: CliRunner, tmp_path: Path) -> None:
    """重复落盘覆盖旧文件（写入前清空，避免残留）。"""
    out = tmp_path / "out.json"
    out.write_text("stale content", encoding="utf-8")
    result = runner.invoke(
        main, ["analyze", str(SAMPLES_DIR / "mech_part.dxf"), "--output", str(out)]
    )
    assert result.exit_code == 0, result.output
    data = json.loads(out.read_text(encoding="utf-8"))
    _top_level_keys(data)


def test_analyze_dwg_oda_unavailable_errors(
    runner: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DWG 输入但 ODA 不可用 → CADREAD_EXIT=2（docs/06 §2.4 失败约定 / D-M24）。

    monkeypatch is_available=False，避免真连 ODA（真连路径留给 QA 复验）。
    """
    from vv.adapters.oda_bridge import OdaConverterAdapter

    monkeypatch.setattr(OdaConverterAdapter, "is_available", lambda self: False)
    dwg = tmp_path / "fake.dwg"
    dwg.write_bytes(b"not a real dwg")
    out = tmp_path / "out.json"
    result = runner.invoke(main, ["analyze", str(dwg), "--output", str(out)])
    assert result.exit_code == 2
    assert "ODA" in result.stderr
    assert "CADREAD_EXIT=2" in result.stderr
    assert not out.exists()


# ---------- M3 新增：模式矩阵与退出码（docs/11 §9.2 / D-M18/D-M24） ----------


def test_analyze_mode_vector_single_route(runner: CliRunner, tmp_path: Path) -> None:
    """--mode vector → DrawingReport：vector 有值、vision/fusion=null（D-M17）。"""
    out = tmp_path / "out.json"
    result = runner.invoke(
        main,
        ["analyze", str(SAMPLES_DIR / "mech_part.dxf"), "--mode", "vector", "--output", str(out)],
    )
    assert result.exit_code == 0, result.output
    data = json.loads(out.read_text(encoding="utf-8"))
    _top_level_keys(data)
    assert data["mode"] == "vector"
    assert data["vector"] is not None
    assert data["vision"] is None
    assert data["fusion"] is None


def test_analyze_mode_vision_single_route(runner: CliRunner, tmp_path: Path) -> None:
    """--mode vision → DrawingReport：vision 有值、vector/fusion=null（D-M17）。"""
    out = tmp_path / "out.json"
    result = runner.invoke(
        main,
        ["analyze", str(SAMPLES_DIR / "mech_part.dxf"), "--mode", "vision", "--output", str(out)],
    )
    # 视觉单路：本机无 MinerU/Ollama 时 VisionService 内部降级 → 退出码 0（单路降级语义 D-M24）
    assert result.exit_code == 0, result.output
    data = json.loads(out.read_text(encoding="utf-8"))
    _top_level_keys(data)
    assert data["mode"] == "vision"
    assert data["vision"] is not None
    assert data["vector"] is None
    assert data["fusion"] is None
    # degraded 聚合：vision 路可能降级（服务不可用），顶层 degraded 如实标记
    assert "degraded" in data


def test_analyze_mode_fusion_equivalent(runner: CliRunner, tmp_path: Path) -> None:
    """--mode fusion：执行等价 auto，mode 字段如实记录（Q2/R19）。"""
    out = tmp_path / "out.json"
    result = runner.invoke(
        main,
        ["analyze", str(SAMPLES_DIR / "mech_part.dxf"), "--mode", "fusion", "--output", str(out)],
    )
    assert result.exit_code == 0, result.output
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["mode"] == "fusion"
    assert data["fusion"] is not None
    assert data["vector"] is not None
    assert data["vision"] is not None


def test_analyze_manifest_structure(runner: CliRunner, tmp_path: Path) -> None:
    """manifest 摘要级产物清单：schemaVersion 与顶层一致 + artifacts 非空（D-M21）。"""
    out = tmp_path / "out.json"
    result = runner.invoke(
        main, ["analyze", str(SAMPLES_DIR / "mech_part.dxf"), "--output", str(out)]
    )
    assert result.exit_code == 0, result.output
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["manifest"]["schemaVersion"] == "2.0.0"
    assert data["manifest"]["generatedAt"]
    assert data["manifest"]["artifacts"]
    kinds = {a["kind"] for a in data["manifest"]["artifacts"]}
    assert "source" in kinds
    assert "vector_report" in kinds


def test_analyze_drawing_type_default(runner: CliRunner, tmp_path: Path) -> None:
    """drawingType 顶层字段默认 unknown（C-2 兜底；单路 vector 无 answer）。"""
    out = tmp_path / "out.json"
    result = runner.invoke(
        main,
        ["analyze", str(SAMPLES_DIR / "mech_part.dxf"), "--mode", "vector", "--output", str(out)],
    )
    assert result.exit_code == 0, result.output
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["drawingType"] == "unknown"
