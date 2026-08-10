"""M2 视觉真连冒烟（docs/10 §5 T05 / §9.2 REAL-19~22）。

真连链路：轴.dwg / 压力机整机.dwg →（DWG 时 ODA→DXF）→ RenderAdapter 渲染
（PNG+PDF 双产物）→ MinerU /parse（OCR）→ Ollama /api/generate（qwen3-vl 语义）
→ VisionReport JSON 落盘。

**先探测本机服务可用性**（MinerU /health、Ollama /api/tags）：可用则真连，
不可用则 pytest.skip 并如实标注（不给假绿，docs/10 §5 T05 硬性纪律）。
ODA 缺失同样 skip（真连路径留给 QA 复验）。

已知局限标注（docs/10 §9.3）：压力机整机多布局 M2 只渲 ModelSpace（Q3）。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import httpx
import pytest

from vv.adapters.oda_bridge import OdaConverterAdapter
from vv.adapters.render_adapter import RenderAdapter
from vv.adapters.vision_adapter import VisionAdapter
from vv.config import VisionConfig
from vv.services.vision_service import VisionService

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "samples"
GENERATED_DIR = SAMPLES_DIR / "generated"
REAL_DIR = SAMPLES_DIR / "real"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
# 真连样本回退源（开发期素材目录；真实 DWG 不入 git）。
SAMPLES_SRC = PROJECT_ROOT / "samples"

_MINERU_HEALTH = "http://127.0.0.1:8000/health"
_OLLAMA_TAGS = "http://127.0.0.1:11434/api/tags"
_OLLAMA_MODEL = "qwen3-vl:30b"


def _services_available() -> tuple[bool, str]:
    """探测本机 MinerU/Ollama 服务可用性（真连前置，不可用给原因）。"""
    reasons: list[str] = []
    try:
        r = httpx.get(_MINERU_HEALTH, timeout=10)
        if r.status_code < 200 or r.status_code >= 300:
            reasons.append(f"MinerU /health 返回 {r.status_code}")
    except httpx.HTTPError as exc:
        reasons.append(f"MinerU 不可达（{exc}）")
    try:
        r = httpx.get(_OLLAMA_TAGS, timeout=10)
        if r.status_code < 200 or r.status_code >= 300:
            reasons.append(f"Ollama /api/tags 返回 {r.status_code}")
        else:
            models = [m.get("name", "") for m in r.json().get("models", [])]
            if _OLLAMA_MODEL not in models:
                reasons.append(f"模型缺失 {_OLLAMA_MODEL}（ollama pull qwen3-vl:30b）")
    except httpx.HTTPError as exc:
        reasons.append(f"Ollama 不可达（{exc}）")
    if reasons:
        return False, "；".join(reasons)
    return True, ""


@pytest.fixture(scope="module")
def services() -> tuple[bool, str]:
    """模块级探活：不可用 → skip（不给假绿，T05 纪律）。"""
    ok, reason = _services_available()
    if not ok:
        pytest.skip(f"视觉服务不可用，跳过真连冒烟（REAL-19~22）：{reason}")
    return True, reason


@pytest.fixture(scope="module", autouse=True)
def _ensure_generated_samples() -> None:
    """确保自产样本存在（make_samples.py）。"""
    if not GENERATED_DIR.is_dir() or not list(GENERATED_DIR.glob("*.dxf")):
        subprocess.run(
            [sys.executable, str(SAMPLES_DIR / "make_samples.py")],
            check=True,
        )


@pytest.fixture(scope="module")
def oda() -> OdaConverterAdapter:
    """真连 ODA 桥（真实 exe）。缺失 → skip + 安装指引。"""
    adapter = OdaConverterAdapter()
    if not adapter.is_available():
        pytest.skip("ODAFileConverter 未安装，请运行 scripts\\install_oda.ps1（REAL-19 需真连）")
    return adapter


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


def _build_service() -> VisionService:
    """真连 VisionService（ODA + Render + Vision 全真）。"""
    return VisionService(
        oda=OdaConverterAdapter(),
        render=RenderAdapter(),
        vision=VisionAdapter(),
        vision_config=VisionConfig(),
    )


def test_real_render_and_vision_shaft(
    services: tuple[bool, str], oda: OdaConverterAdapter
) -> None:
    """REAL-19~21 真连：轴.dwg → 渲染双产物 → MinerU OCR + qwen3-vl 语义 → VisionReport。

    QA 目检点（自动断言弱版）：报告非降级、annotations 非空、answer 非空、JSON 落盘。
    """
    shaft = _find_real(REAL_DIR / "轴.dwg")
    svc = _build_service()
    report = svc.analyze(shaft)
    # 真连断言（弱版：服务可用且渲染成功即不应全降级）
    assert report.degraded.degraded is False, (
        f"轴.dwg 视觉分析不应降级：{report.degraded.model_dump()}"
    )
    assert report.answer.text, "qwen3-vl 应产出语义回答"
    assert report.annotations, "MinerU 应产出 OCR 标注"
    # VisionReport JSON 落盘（冒烟收口）
    run = _tmp_run()
    out = run / "shaft.vision.json"
    out.write_text(report.model_dump_json(by_alias=True, indent=2), encoding="utf-8", newline="\n")
    data = json.loads(out.read_text(encoding="utf-8"))
    assert "answer" in data and "annotations" in data and "summary" in data


def test_real_render_and_vision_press(
    services: tuple[bool, str], oda: OdaConverterAdapter
) -> None:
    """REAL-19~21 真连：压力机整机.dwg → 视觉链路。

    已知局限（docs/10 §9.3 Q3）：多布局只渲 ModelSpace。
    """
    press = _find_real(REAL_DIR / "压力机整机.dwg")
    svc = _build_service()
    report = svc.analyze(press)
    assert report.degraded.degraded is False, (
        f"压力机整机.dwg 视觉分析不应降级：{report.degraded.model_dump()}"
    )
    assert report.answer.text, "qwen3-vl 应产出语义回答"
    assert report.annotations, "MinerU 应产出 OCR 标注"


def test_real_render_products_nonempty(
    services: tuple[bool, str], oda: OdaConverterAdapter
) -> None:
    """REAL-19 渲染真连：真连样本渲染产物 PNG+PDF 存在且非空。"""
    shaft = _find_real(REAL_DIR / "轴.dwg")
    # 先经 ODA 转 DXF（DWG 输入；直通渲染要求 DXF）
    run = _tmp_run()
    in_dir = run / "in"
    in_dir.mkdir(parents=True)
    shutil.copy2(shaft, in_dir / shaft.name)
    products = oda.convert(in_dir, run / "out", "dxf")
    assert products, "ODA 转换无产物"
    render = RenderAdapter()
    result = render.render(products[0], out_dir=run / "render")
    assert result.png_path.stat().st_size > 0
    assert result.pdf_path.stat().st_size > 0


def test_real_vision_rendered_dxf_direct(
    services: tuple[bool, str], oda: OdaConverterAdapter
) -> None:
    """REAL-19~21 真连：DXF 直通（自产中文样本，不依赖 ODA）→ 视觉链路。"""
    # 自产中文 DXF 渲染 + 视觉（UT 已覆盖渲染，这里验证服务链路 on 中文样本）
    svc = _build_service()
    dxf = GENERATED_DIR / "render_chinese.dxf"
    report = svc.analyze(dxf, dxf_path=dxf)
    assert report.degraded.degraded is False, (
        f"render_chinese.dxf 视觉分析不应降级：{report.degraded.model_dump()}"
    )
    assert report.answer.text
