"""渲染管线 UT（M2 新增，docs/10 §9.2 UT-REN-01~05）。

断言：渲染双产物（PNG+PDF 存在且非空）、中文字体渲染不抛 + 文件大小阈值、
空图抛 RenderError（Service 转降级）、is_available 不抛、RenderResult 字段。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from vv.adapters.render_adapter import RenderAdapter, RenderResult
from vv.exceptions import RenderError

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "samples" / "generated"

# 非空图渲染产物最小字节阈值（极简图也远大于此；空图会抛错）。
_MIN_SIZE_BYTES = 1000


@pytest.fixture(scope="module", autouse=True)
def _ensure_samples() -> None:
    """确保程序化样本已生成（make_samples.py）。"""
    if not SAMPLES_DIR.is_dir() or not list(SAMPLES_DIR.glob("*.dxf")):
        subprocess.run(
            [sys.executable, str(Path(__file__).resolve().parents[1] / "samples" / "make_samples.py")],
            check=True,
        )


@pytest.fixture()
def adapter() -> RenderAdapter:
    return RenderAdapter()


def test_render_dual_products(adapter: RenderAdapter, tmp_path: Path) -> None:
    """UT-REN-01 渲染双产物：PNG+PDF 存在且非空。"""
    result = adapter.render(SAMPLES_DIR / "mech_part.dxf", out_dir=tmp_path)
    assert result.png_path.is_file()
    assert result.pdf_path.is_file()
    assert result.png_path.stat().st_size > 0
    assert result.pdf_path.stat().st_size > 0


def test_render_chinese_no_error_and_nonempty(adapter: RenderAdapter, tmp_path: Path) -> None:
    """UT-REN-02 中文渲染不抛 + 文件大小阈值（非空图；无豆腐块断言=不抛+非空）。"""
    result = adapter.render(SAMPLES_DIR / "render_chinese.dxf", out_dir=tmp_path)
    assert result.png_path.stat().st_size > _MIN_SIZE_BYTES
    assert result.pdf_path.stat().st_size > _MIN_SIZE_BYTES


def test_render_empty_raises(adapter: RenderAdapter, tmp_path: Path) -> None:
    """UT-REN-03 空图 → 抛 RenderError（Service 层捕获转降级 reason=render_failed）。"""
    with pytest.raises(RenderError) as excinfo:
        adapter.render(SAMPLES_DIR / "empty.dxf", out_dir=tmp_path)
    assert "空" in str(excinfo.value) or "渲染源为空" in str(excinfo.value)


def test_render_missing_source_raises(adapter: RenderAdapter, tmp_path: Path) -> None:
    """渲染源不存在 → RenderError。"""
    with pytest.raises(RenderError):
        adapter.render(tmp_path / "nope.dxf", out_dir=tmp_path)


def test_render_unsupported_layout_raises(adapter: RenderAdapter, tmp_path: Path) -> None:
    """layout 参数缝：M2 只支持 modelspace，其余值抛 RenderError（多布局 P2 预留，Q3）。"""
    with pytest.raises(RenderError) as excinfo:
        adapter.render(SAMPLES_DIR / "mech_part.dxf", out_dir=tmp_path, layout="paperspace1")
    assert "modelspace" in str(excinfo.value)


def test_render_layout_modelspace_ok(adapter: RenderAdapter, tmp_path: Path) -> None:
    """layout="modelspace" 显式传参 OK（参数缝可用）。"""
    result = adapter.render(SAMPLES_DIR / "mech_part.dxf", out_dir=tmp_path, layout="modelspace")
    assert result.png_path.is_file()
    assert result.pdf_path.is_file()


def test_is_available_returns_bool(adapter: RenderAdapter) -> None:
    """UT-REN-04 is_available：不抛；本机 matplotlib 已装 → True。"""
    assert adapter.is_available() is True


def test_render_result_fields(adapter: RenderAdapter, tmp_path: Path) -> None:
    """UT-REN-05 RenderResult 字段：png_path/pdf_path 类型与存在性。"""
    result = adapter.render(SAMPLES_DIR / "mech_part.dxf", out_dir=tmp_path)
    assert isinstance(result, RenderResult)
    assert isinstance(result.png_path, Path)
    assert isinstance(result.pdf_path, Path)
    assert result.png_path.suffix == ".png"
    assert result.pdf_path.suffix == ".pdf"
    assert result.png_path.exists()
    assert result.pdf_path.exists()


def test_render_output_naming_convention(adapter: RenderAdapter, tmp_path: Path) -> None:
    """输出文件名约定：<stem>.png / <stem>.pdf（docs/10 §7 第 1 条）。"""
    result = adapter.render(SAMPLES_DIR / "mech_part.dxf", out_dir=tmp_path)
    assert result.png_path.name == "mech_part.png"
    assert result.pdf_path.name == "mech_part.pdf"
