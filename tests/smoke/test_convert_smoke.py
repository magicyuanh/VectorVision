"""转换冒烟（真连，依赖 ODA；docs/09 §2.6 / 04 §5.2 交付物④ + 07 §2.2 P3 探活复用）。

优先跑通「产物轮询」路径（R1 ③）——真连第一优先验证 ODA 异步行为：
- 用例 1（真连优先）：自产 DXF → ODA 转 DWG → 再转 DXF（往返冒烟，验证桥本身 +
  参数顺序 R2 + 产物轮询完成判定；不依赖 returncode；**仅 DXF 产物，v1.3 R14**）
- 用例 2（v1.3 R10）：convert(fmt="pdf") → 抛 ConversionError 且 message 含
  「vv 当前不支持 PDF 输出」（白名单校验生效、不传参 ODA）
- 用例 3：自产 DXF 转 DXF(ACAD2018)，产物可被 ezdxf.load 加载（F2-2）
- 用例 4：真连核心样本：轴.dwg 6 尺寸 measurement 比对（67/30/30/32/24.5/36 校准）+
  压力机整机.dwg 18 尺寸 + 中文图层 + 布局≥2 + INSERT 块引用 BOM 雏形

ODA 缺失 → pytest.skip + 指向 install_oda.ps1。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import ezdxf
import pytest

from vv.adapters.dxf_adapter import EzdxfAdapter
from vv.adapters.oda_bridge import OdaConverterAdapter
from vv.exceptions import ConversionError
from vv.services.vector_service import VectorService

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "samples"
GENERATED_DIR = SAMPLES_DIR / "generated"
REAL_DIR = SAMPLES_DIR / "real"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
# 真连样本回退源（开发期素材目录；真实 DWG 不入 git）。
SAMPLES_SRC = PROJECT_ROOT / "samples"

REAL_EXPECTED_SHAFT = [67.0, 30.0, 30.0, 32.0, 24.5, 36.0]  # 轴.dwg 6 尺寸（用户确认固化）


@pytest.fixture(scope="module")
def oda() -> OdaConverterAdapter:
    """真连 ODA 桥（真实 exe）。缺失 → skip + 安装指引。"""
    adapter = OdaConverterAdapter()
    if not adapter.is_available():
        pytest.skip("ODAFileConverter 未安装，请运行 scripts\\install_oda.ps1")
    return adapter


@pytest.fixture(scope="module", autouse=True)
def _ensure_generated_samples() -> None:
    """确保自产样本存在（make_samples.py）。"""
    if not GENERATED_DIR.is_dir() or not list(GENERATED_DIR.glob("*.dxf")):
        subprocess.run(
            [sys.executable, str(SAMPLES_DIR / "make_samples.py")],
            check=True,
        )


def _find_real(path: Path) -> Path:
    """真连样本定位：优先 tests/samples/real/，回退仓库根 samples/。"""
    if path.exists():
        return path
    fallback = SAMPLES_SRC / path.name
    if fallback.exists():
        return fallback
    pytest.skip(f"真连样本缺失：{path.name}（请从 samples/ 复制到 tests/samples/real/ 或保留 samples/）")
    raise AssertionError("unreachable")


def _tmp_run() -> Path:
    """英文临时目录（R4）：tmp/run-<uuid>/。"""
    base = Path(os.environ.get("TEMP", ".")) / "vv-smoke"
    run = base / f"run-{uuid.uuid4().hex}"
    run.mkdir(parents=True, exist_ok=True)
    return run


def test_real_oda_roundtrip(oda: OdaConverterAdapter) -> None:
    """用例 1（真连优先）：自产 DXF → ODA 转 DWG → 再转 DXF（往返冒烟，仅 DXF，R14）。

    验证桥本身 + 参数顺序 + 产物轮询完成判定（不依赖 returncode）。
    """
    src = GENERATED_DIR / "mech_part.dxf"
    run = _tmp_run()
    in_dxf1 = run / "dxf1"  # 输入：DXF
    out_dwg = run / "out_dwg"  # 输出：DWG
    in_dxf1.mkdir(parents=True)
    shutil.copy2(src, in_dxf1 / "mech_part.dxf")

    # DXF → DWG（往返第一段，fmt="dwg"）
    products_dwg = oda.convert(in_dxf1, out_dwg, "dwg")
    assert products_dwg, "往返第一段（DXF→DWG）无产物"

    # 用 DWG 作为二次输入（DWG → DXF；v1.3 R14：无 PDF 段）
    in_dwg2 = run / "dwg2"
    in_dwg2.mkdir(parents=True)
    shutil.copy2(products_dwg[0], in_dwg2 / "mech_part.dwg")
    out_dxf2 = run / "out_dxf2"
    products_dxf2 = oda.convert(in_dwg2, out_dxf2, "dxf")
    assert products_dxf2, "往返 DXF 无产物"
    # 产物可被 ezdxf 加载（F2-2）
    doc = ezdxf.readfile(str(products_dxf2[0]))
    assert doc is not None


def test_real_pdf_fmt_raises(oda: OdaConverterAdapter) -> None:
    """用例 2（v1.3 R10）：convert(fmt="pdf") → 抛 ConversionError 且 message 含白名单文案。

    断言白名单校验生效、不传参 ODA（无需任何输入目录/产物）。
    """
    run = _tmp_run()
    with pytest.raises(ConversionError) as excinfo:
        oda.convert(run / "in", run / "out", "pdf")
    assert "vv 当前不支持 PDF 输出" in str(excinfo.value)


def test_real_dxf_to_dxf_loadable(oda: OdaConverterAdapter) -> None:
    """用例 3：自产 DXF → DWG → DXF(ACAD2018)，产物可被 ezdxf.load 加载（F2-2）。

    ODA 的 fmt="dxf" 输入必须是 DWG（_FMT_SPEC["dxf"]=("dwg","dxf")），故先经
    fmt="dwg" 把自产 DXF 转 DWG，再转回 DXF，验证最终 DXF 可加载。
    """
    src = GENERATED_DIR / "mech_part.dxf"
    run = _tmp_run()
    in_dxf = run / "in_dxf"
    in_dxf.mkdir(parents=True)
    shutil.copy2(src, in_dxf / "mech_part.dxf")
    out_dwg = run / "out_dwg"
    products_dwg = oda.convert(in_dxf, out_dwg, "dwg")
    assert products_dwg, "第一段（DXF→DWG）无产物"

    in_dwg = run / "in_dwg"
    in_dwg.mkdir(parents=True)
    shutil.copy2(products_dwg[0], in_dwg / "mech_part.dwg")
    out_dxf = run / "out_dxf"
    products = oda.convert(in_dwg, out_dxf, "dxf", version="ACAD2018")
    assert products, "第二段（DWG→DXF）无产物"
    doc = ezdxf.readfile(str(products[0]))
    assert len(list(doc.modelspace())) > 0


def test_real_shaft_dimensions(oda: OdaConverterAdapter) -> None:
    """真连核心：轴.dwg 6 尺寸 measurement 提取比对（F3-3，expected 固化校准）。

    measurement = ezdxf get_measurement() 几何重算值（不四舍五入）；与 expected 逐条匹配。
    """
    shaft = _find_real(REAL_DIR / "轴.dwg")
    svc = VectorService(oda=oda, ezdxf=EzdxfAdapter())
    report = svc.analyze(shaft)
    assert report.degraded.degraded is False, f"轴.dwg 不应降级：{report.degraded.model_dump()}"
    measurements = sorted(d.measurement for d in report.dimensions)
    assert len(measurements) == 6, f"轴.dwg 应有 6 尺寸，实际 {len(measurements)}"
    for got, expected in zip(measurements, sorted(REAL_EXPECTED_SHAFT), strict=True):
        assert got == pytest.approx(expected, abs=0.01), (
            f"轴.dwg measurement 不一致：{got} != {expected}（几何重算值，允许 <0.01 浮点差）"
        )


def test_real_press_dimensions_and_layers(oda: OdaConverterAdapter) -> None:
    """真连核心：压力机整机.dwg 18 尺寸 + 中文图层 + 布局≥2 + INSERT BOM 雏形（F3-4 已知局限）。"""
    press = _find_real(REAL_DIR / "压力机整机.dwg")
    svc = VectorService(oda=oda, ezdxf=EzdxfAdapter())
    report = svc.analyze(press)
    assert report.degraded.degraded is False, f"压力机整机.dwg 不应降级：{report.degraded.model_dump()}"
    assert len(report.dimensions) == 18, f"压力机整机.dwg 应有 18 尺寸，实际 {len(report.dimensions)}"
    # 中文图层存在
    chinese_layers = [layer.name for layer in report.layers if any("\u4e00" <= ch <= "\u9fff" for ch in layer.name)]
    assert chinese_layers, "压力机整机.dwg 应含中文图层"
    # 布局数（从 ezdxf 读 layouts；analyze 产物不含布局，这里用 doc 直接查）
    # 布局≥2：Model + 至少 1 Paper space
    run = _tmp_run()
    in_dir = run / "in"
    in_dir.mkdir(parents=True)
    shutil.copy2(press, in_dir / press.name)
    dxf_products = oda.convert(in_dir, run / "out", "dxf")
    assert dxf_products
    doc = ezdxf.readfile(str(dxf_products[0]))
    layout_names = [layout.name for layout in doc.layouts]
    assert len(layout_names) >= 2, f"布局数应≥2，实际 {len(layout_names)}: {layout_names}"
    # INSERT 块引用（BOM 雏形 F3-4，已知局限：无装配 BOM 图，仅验证引用存在）
    assert len(report.blocks) >= 1, "压力机整机.dwg 应含 INSERT 块引用"
    total_inserts = sum(b.count for b in report.blocks)
    assert total_inserts >= 1
