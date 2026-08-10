"""提取器 UT（T04 / docs/09 T05）。

断言：五提取器字段级正确（自产样本）、measurement 精确、中文不乱码、空图降级、
IMAGE-only 不算 empty（R6）、损坏 recover 兜底返回 recovered 标记（R3）、
recover 也失败 → ExtractionError。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from vv.adapters.dxf_adapter import EzdxfAdapter
from vv.exceptions import ExtractionError
from vv.models.report import VectorReport
from vv.services.vector_service import VectorService

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "samples" / "generated"


@pytest.fixture(scope="module", autouse=True)
def _ensure_samples() -> None:
    """确保程序化样本已生成（make_samples.py）。"""
    if not SAMPLES_DIR.is_dir() or not list(SAMPLES_DIR.glob("*.dxf")):
        import subprocess
        import sys

        subprocess.run(
            [sys.executable, str(Path(__file__).resolve().parents[1] / "samples" / "make_samples.py")],
            check=True,
        )


@pytest.fixture()
def adapter() -> EzdxfAdapter:
    return EzdxfAdapter()


def test_load_normal(adapter: EzdxfAdapter) -> None:
    """正常 DXF → (doc, recovered=False)。"""
    doc, recovered = adapter.load(SAMPLES_DIR / "mech_part.dxf")
    assert recovered is False
    assert doc is not None


def test_load_recover_marker(adapter: EzdxfAdapter) -> None:
    """损坏 DXF → recover 兜底返回 recovered=True（R3 可测试区分）。"""
    doc, recovered = adapter.load(SAMPLES_DIR / "corrupt.dxf")
    assert recovered is True
    assert doc is not None


def test_load_recover_fails_raises(adapter: EzdxfAdapter, tmp_path: Path) -> None:
    """recover 也失败 → ExtractionError（含路径与原因，F2-3）。"""
    bad = tmp_path / "bad.dxf"
    bad.write_bytes(b"\x00\x01\x02 not a dxf at all")
    with pytest.raises(ExtractionError) as excinfo:
        adapter.load(bad)
    assert "bad.dxf" in str(excinfo.value)


def test_extract_layers_mech_part(adapter: EzdxfAdapter) -> None:
    """图层提取：ACI→RGB 开关冻锁 entity_count。"""
    doc, _ = adapter.load(SAMPLES_DIR / "mech_part.dxf")
    layers = adapter.extract_layers(doc)
    by_name = {layer.name: layer for layer in layers}
    assert "尺寸" in by_name
    assert by_name["尺寸"].color_index == 1
    assert by_name["尺寸"].color_rgb == "#FF0000"
    assert by_name["冻结层"].is_frozen is True
    assert by_name["轮廓"].is_on is True
    # entity_count：轮廓层有 4 线 + 2 圆(c, c2) + 1 TEXT + 1 MTEXT = 8（INSERT 默认层 0）
    assert by_name["轮廓"].entity_count == 8


def test_extract_texts_chinese_no_garbled(adapter: EzdxfAdapter) -> None:
    """中文 TEXT/MTEXT 不乱码（F3-2）。"""
    doc, _ = adapter.load(SAMPLES_DIR / "chinese_annot.dxf")
    texts = adapter.extract_texts(doc)
    contents = [t.content for t in texts]
    assert any("压力机 总装图" in c for c in contents)
    assert any("技术要求" in c for c in contents)
    assert any("未注圆角" in c for c in contents)
    # MTEXT 去格式码（\P → \n）
    mtext = next(t for t in texts if t.kind == "MTEXT")
    assert "\n" in mtext.content or "1." in mtext.content


def test_extract_dimensions_measurement_precise(adapter: EzdxfAdapter) -> None:
    """measurement 与构造已知值一致（F3-3 核心，不四舍五入）。"""
    doc, _ = adapter.load(SAMPLES_DIR / "mech_part.dxf")
    dims = adapter.extract_dimensions(doc)
    measurements = sorted(d.measurement for d in dims)
    # radius 12.5 / diameter 30.0 / linear 67.0（measurement 不四舍五入，用 approx 比较浮点）
    assert measurements == pytest.approx([12.5, 30.0, 67.0])
    linear = next(d for d in dims if d.dim_type == "linear")
    assert linear.def_point.x == pytest.approx(0.0)
    assert len(linear.ext_line_points) >= 2
    assert linear.handle  # 非空
    assert linear.layer == "尺寸"


def test_extract_dim_types(adapter: EzdxfAdapter) -> None:
    """dim_type 映射：radius/diameter/linear。"""
    doc, _ = adapter.load(SAMPLES_DIR / "mech_part.dxf")
    dims = adapter.extract_dimensions(doc)
    types = sorted(d.dim_type for d in dims)
    assert types == ["diameter", "linear", "radius"]


def test_extract_blocks_bom(adapter: EzdxfAdapter) -> None:
    """块提取：同名块聚合 count（BOM 雏形 F3-4）。"""
    doc, _ = adapter.load(SAMPLES_DIR / "assembly_multi.dxf")
    blocks = adapter.extract_blocks(doc)
    by_name = {b.name: b for b in blocks}
    assert set(by_name) == {"BOLT_M8", "NUT_M8", "WASHER_M8"}
    assert by_name["BOLT_M8"].count == 3
    assert by_name["BOLT_M8"].attributes.get("PART_NO") == "P-0"  # 首引用属性


def test_extract_entity_stats_mech_part(adapter: EzdxfAdapter) -> None:
    """实体统计：counts + bounds。"""
    doc, _ = adapter.load(SAMPLES_DIR / "mech_part.dxf")
    stats = adapter.extract_entity_stats(doc)
    assert stats.is_empty is False
    assert stats.counts["LINE"] == 4
    assert stats.counts["DIMENSION"] == 3
    assert stats.bounds is not None
    assert stats.bounds.max.x > stats.bounds.min.x


def test_empty_dxf_is_empty(adapter: EzdxfAdapter) -> None:
    """空图 → is_empty=True（modelspace 无任何实体，R6）。"""
    doc, _ = adapter.load(SAMPLES_DIR / "empty.dxf")
    stats = adapter.extract_entity_stats(doc)
    assert stats.is_empty is True
    assert stats.bounds is None


def test_image_only_not_empty(adapter: EzdxfAdapter) -> None:
    """IMAGE-only → is_empty=False 正常输出 + counts 记录 IMAGE（R6）。"""
    doc, _ = adapter.load(SAMPLES_DIR / "image_only.dxf")
    stats = adapter.extract_entity_stats(doc)
    assert stats.is_empty is False
    assert stats.counts.get("IMAGE", 0) >= 1


def test_extract_entity_stats_mech_part_bounds_valid(adapter: EzdxfAdapter) -> None:
    """包围盒含 67 尺寸延伸范围（线性尺寸 defpoint3 在 x=67）。"""
    doc, _ = adapter.load(SAMPLES_DIR / "mech_part.dxf")
    stats = adapter.extract_entity_stats(doc)
    assert stats.bounds is not None
    assert stats.bounds.max.x >= 67.0


# ---------- VectorService 编排 ----------


class FakeOda:
    """假 ODA：可配置抛 ConversionError / 产物缺失。"""

    def __init__(self, *, available: bool = True, fail: bool = False) -> None:
        self.available = available
        self.fail = fail

    def is_available(self) -> bool:
        return self.available

    def convert(self, *args: object, **kwargs: object) -> list[Path]:
        from vv.exceptions import ConversionError

        if self.fail:
            raise ConversionError("模拟 ODA 转换失败", errors=[{"input": "a.dwg", "error": "产物缺失"}])
        return []


def test_analyze_dxf_path_direct(adapter: EzdxfAdapter, tmp_path: Path) -> None:
    """dxf_path 显式 → 直通（跳过 ODA），不降级。"""
    svc = VectorService(oda=FakeOda(), ezdxf=adapter)
    report = svc.analyze(tmp_path / "unused.dwg", dxf_path=SAMPLES_DIR / "mech_part.dxf")
    assert isinstance(report, VectorReport)
    assert report.degraded.degraded is False
    assert len(report.dimensions) == 3
    assert report.entity_stats.is_empty is False


def test_analyze_recovered_marks_degraded(adapter: EzdxfAdapter, tmp_path: Path) -> None:
    """recover 兜底成功 → Service 强制 degraded=True + reason=dxf_recovered（R3）。"""
    svc = VectorService(oda=FakeOda(), ezdxf=adapter)
    report = svc.analyze(tmp_path / "unused.dwg", dxf_path=SAMPLES_DIR / "corrupt.dxf")
    assert report.degraded.degraded is True
    assert report.degraded.reason == "dxf_recovered"


def test_analyze_empty_marks_degraded(adapter: EzdxfAdapter, tmp_path: Path) -> None:
    """空图 → degraded=True + reason=dxf_empty。"""
    svc = VectorService(oda=FakeOda(), ezdxf=adapter)
    report = svc.analyze(tmp_path / "unused.dwg", dxf_path=SAMPLES_DIR / "empty.dxf")
    assert report.degraded.degraded is True
    assert report.degraded.reason == "dxf_empty"


def test_analyze_oda_failure_degrades(adapter: EzdxfAdapter, tmp_path: Path) -> None:
    """负向单测（R5）：ODA 转换失败 → degraded 三字段且不抛。"""
    svc = VectorService(oda=FakeOda(fail=True), ezdxf=adapter)
    report = svc.analyze(tmp_path / "a.dwg")  # 无 dxf_path → 走 ODA
    assert isinstance(report, VectorReport)
    assert report.degraded.degraded is True
    assert report.degraded.reason == "dxf_convert_failed"
    assert report.degraded.detail  # 非空（错误列表摘要）
    assert report.degraded.fallback_mode is None


def test_analyze_oda_unavailable_raises(adapter: EzdxfAdapter, tmp_path: Path) -> None:
    """ODA 不可用且无 dxf_path → 抛 OdaNotInstalledError（致命，docs/09 §2.4）。"""
    from vv.exceptions import OdaNotInstalledError

    svc = VectorService(oda=FakeOda(available=False), ezdxf=adapter)
    with pytest.raises(OdaNotInstalledError):
        svc.analyze(tmp_path / "a.dwg")
