"""CLI analyze --output UT（M1 增量，docs/09 §5 输出规范）。

断言：--output 落盘（文件存在、合法 JSON、camelCase 键、UTF-8 中文正常、
UTF-8 无 BOM、indent=2、LF）；--quiet 只打印路径；无 --output 时 JSON 输出到
stdout；目录不存在自动创建。用自产 DXF 样本测 CLI 链路（不真连，ODA 不参与）。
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
            [sys.executable, str(Path(__file__).resolve().parents[1] / "samples" / "make_samples.py")],
            check=True,
        )


@pytest.fixture()
def runner() -> CliRunner:
    return CliRunner()


def _assert_utf8_no_bom(path: Path) -> None:
    """UTF-8 无 BOM 断言（docs/09 §5 第 1 条）。"""
    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")


def test_analyze_output_writes_json_file(runner: CliRunner, tmp_path: Path) -> None:
    """--output 落盘：文件存在 + 合法 JSON + camelCase 键。"""
    out = tmp_path / "out.json"
    result = runner.invoke(main, ["analyze", str(SAMPLES_DIR / "mech_part.dxf"), "--output", str(out)])
    assert result.exit_code == 0, result.output
    assert out.is_file()
    data = json.loads(out.read_text(encoding="utf-8"))
    # camelCase 键（docs/05 §4.6）
    assert "entityStats" in data
    assert "degraded" in data
    assert "isEmpty" in data["entityStats"]
    assert "dimText" in data["dimensions"][0]
    # snake_case 不泄漏
    assert "entity_stats" not in out.read_text(encoding="utf-8")
    # stdout 打印产物路径（docs/06 §2.4）
    assert str(out) in result.output


def test_analyze_output_utf8_chinese(runner: CliRunner, tmp_path: Path) -> None:
    """落盘 JSON 中文正常（ensure_ascii=False）+ UTF-8 无 BOM。"""
    out = tmp_path / "out.json"
    result = runner.invoke(main, ["analyze", str(SAMPLES_DIR / "chinese_annot.dxf"), "--output", str(out)])
    assert result.exit_code == 0, result.output
    _assert_utf8_no_bom(out)
    text = out.read_text(encoding="utf-8")
    assert "压力机 总装图" in text  # 中文原文，无 \uXXXX
    assert "技术要求" in text


def test_analyze_output_creates_parent_dir(runner: CliRunner, tmp_path: Path) -> None:
    """输出目录不存在 → 自动创建。"""
    out = tmp_path / "nested" / "deep" / "out.json"
    result = runner.invoke(main, ["analyze", str(SAMPLES_DIR / "mech_part.dxf"), "--output", str(out)])
    assert result.exit_code == 0, result.output
    assert out.is_file()
    json.loads(out.read_text(encoding="utf-8"))


def test_analyze_output_indent_and_lf(runner: CliRunner, tmp_path: Path) -> None:
    """落盘格式：indent=2 + LF 换行（docs/09 §5 第 7 条）。"""
    out = tmp_path / "out.json"
    result = runner.invoke(main, ["analyze", str(SAMPLES_DIR / "mech_part.dxf"), "--output", str(out)])
    assert result.exit_code == 0, result.output
    text = out.read_text(encoding="utf-8")
    assert '"entityStats": {' in text  # indent=2（顶层键后跟空格 + 换行）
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
    """无 --output → JSON 输出到 stdout（替代 M0 占位报错）。"""
    result = runner.invoke(main, ["analyze", str(SAMPLES_DIR / "mech_part.dxf")])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert "entityStats" in data
    assert "degraded" in data


def test_analyze_output_overwrites_existing(runner: CliRunner, tmp_path: Path) -> None:
    """重复落盘覆盖旧文件（写入前清空，避免残留）。"""
    out = tmp_path / "out.json"
    out.write_text("stale content", encoding="utf-8")
    result = runner.invoke(main, ["analyze", str(SAMPLES_DIR / "mech_part.dxf"), "--output", str(out)])
    assert result.exit_code == 0, result.output
    data = json.loads(out.read_text(encoding="utf-8"))
    assert "entityStats" in data


def test_analyze_dwg_oda_unavailable_errors(runner: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """DWG 输入但 ODA 不可用 → CadReadError → CADREAD_EXIT=2（docs/06 §2.4 失败约定）。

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
