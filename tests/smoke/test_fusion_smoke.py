"""M3 融合真连冒烟（docs/11 §9.2 REAL-23~25 / docs/07 §5.2）+ P1 语义收口（docs/13 §7.3）。

真连链路：轴.dwg / 压力机整机.dwg → FusionService.analyze(mode="auto")
→ 双路并行（VectorService 精确提取 + VisionService 视觉理解）→ 交叉校验
→ DrawingReport JSON 落盘。

**先探测本机服务可用性**（MinerU /health、Ollama /api/tags）：可用则真连，
不可用则 pytest.skip 并如实标注（不给假绿，docs/10 §5 T05 硬性纪律）。
ODA 缺失同样 skip（真连路径留给 QA 复验）。

P1（docs/13 Q3A/Q5A/Q2A）：
REAL-23 轴.dwg → C-1 短路 → verdict=unverifiable + coverage=null（0.5 medium）；
REAL-24 压力机整机.dwg → 表格过滤后真实尺寸数字参与配对 → verdict=conflicted +
level=low（Q5A）+ coverage≈0.111；结合 F3-3 人工核对（DXF 全对）验证
「0% 一致率 ≠ 图纸错误」的语义澄清。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

import httpx
import pytest

from vv.adapters.dxf_adapter import EzdxfAdapter
from vv.adapters.oda_bridge import OdaConverterAdapter
from vv.adapters.render_adapter import RenderAdapter
from vv.adapters.vision_adapter import VisionAdapter
from vv.config import ServiceConfig, VisionConfig
from vv.services.fusion_service import FusionService
from vv.services.vector_service import VectorService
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
        pytest.skip(f"视觉服务不可用，跳过 M3 融合真连冒烟（REAL-23~25）：{reason}")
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
        pytest.skip("ODAFileConverter 未安装，请运行 scripts\\install_oda.ps1（REAL-23 需真连）")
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


def _build_service() -> FusionService:
    """真连 FusionService（ODA + Vector + Render + Vision 全真，D-M13 两路各自转换）。"""
    service_config = ServiceConfig()
    return FusionService(
        vision=VisionService(
            oda=OdaConverterAdapter(),
            render=RenderAdapter(),
            vision=VisionAdapter(),
            config=service_config,
            vision_config=VisionConfig(),
        ),
        vector=VectorService(
            oda=OdaConverterAdapter(),
            ezdxf=EzdxfAdapter(),
            config=service_config,
        ),
    )


def test_real_fusion_shaft(services: tuple[bool, str], oda: OdaConverterAdapter) -> None:
    """REAL-23 真连：轴.dwg → 双路并行融合 → DrawingReport 三块齐全 + manifest。

    P1（docs/13 §7.3 unverifiable 分支）：C-1 短路（OCR 无可解析尺寸数字，图片引用已过滤）
    → crossCheck=[]、summary 0/0/0、coverage=null、verdict=unverifiable、0.5 medium、
    notes「以路径 B 为准」。
    """
    shaft = _find_real(REAL_DIR / "轴.dwg")
    svc = _build_service()
    report = svc.analyze(shaft, mode="auto")
    assert report.degraded.degraded is False, (
        f"轴.dwg 融合分析不应降级：{report.degraded.model_dump()}"
    )
    # 三块齐全（D-M17）
    assert report.vision is not None, "轴.dwg 视觉路应有 VisionReport"
    assert report.vector is not None, "轴.dwg 矢量路应有 VectorReport"
    assert report.fusion is not None, "轴.dwg 融合应有 FusionResult"
    # 顶层结构（D-M19/D-M20/D-M21 + P1 Q4A）
    assert report.schema_version == "2.1.0"
    assert report.manifest.artifacts, "manifest 应有产物清单"
    kinds = {a.kind for a in report.manifest.artifacts}
    assert "vector_report" in kinds and "ocr_annotations" in kinds
    # 矢量路 6 尺寸（expected 固化值，docs/07 §3.3）
    assert len(report.vector.dimensions) == 6, (
        f"轴.dwg 应有 6 尺寸，实际 {len(report.vector.dimensions)}"
    )
    # 交叉校验 summary 三态（D-M15）+ P1 语义（docs/13 §7.3 unverifiable 分支）
    summary = report.fusion.summary
    assert summary.total == summary.matched + summary.missing + summary.conflict
    assert (summary.matched, summary.missing, summary.conflict, summary.total) == (0, 0, 0, 0)
    assert summary.coverage is None, "轴.dwg C-1 短路 → coverage=null"
    conf = report.fusion.confidence
    assert conf.verdict == "unverifiable", "轴.dwg → verdict=unverifiable（C-1 短路）"
    assert conf.overall == 0.5
    assert conf.level == "medium"
    assert any("以路径 B 为准" in n for n in report.fusion.notes)
    # JSON 落盘（冒烟收口）
    run = _tmp_run()
    out = run / "shaft.fusion.json"
    out.write_text(
        report.model_dump_json(by_alias=True, indent=2), encoding="utf-8", newline="\n"
    )
    data = json.loads(out.read_text(encoding="utf-8"))
    for key in ("schemaVersion", "meta", "mode", "manifest", "degraded", "drawingType", "vision", "vector", "fusion"):
        assert key in data, f"DrawingReport 顶层键缺失: {key}"
    assert data["schemaVersion"] == "2.1.0"
    assert data["fusion"]["summary"]["coverage"] is None
    assert data["fusion"]["confidence"]["verdict"] == "unverifiable"


def test_real_fusion_press(services: tuple[bool, str], oda: OdaConverterAdapter) -> None:
    """REAL-24 真连：压力机整机.dwg → 18 尺寸双路融合 + P1 语义（conflicted + 低覆盖率）。

    交叉一致率 = matched / (matched + conflict)（docs/07 §3.4 保持，Q1A）；
    覆盖率 = (matched+conflict) / total（docs/13 Q2A）；
    P1 预期（docs/13 §7.3）：summary 0/16/2、coverage≈0.111、verdict=conflicted、
    level=low（Q5A）、basis 含「覆盖率 11.1%」；结合 F3-3 人工核对（DXF 全对）验证
    「0% 一致率 ≠ 图纸错误」的语义澄清。
    已知局限（docs/10 §9.3 Q3）：多布局只渲 ModelSpace。
    """
    press = _find_real(REAL_DIR / "压力机整机.dwg")
    svc = _build_service()
    report = svc.analyze(press, mode="auto")
    assert report.degraded.degraded is False, (
        f"压力机整机.dwg 融合分析不应降级：{report.degraded.model_dump()}"
    )
    assert report.vector is not None
    assert report.fusion is not None
    # 矢量路 18 尺寸（expected 固化值，docs/07 §3.3）
    assert len(report.vector.dimensions) == 18, (
        f"压力机整机.dwg 应有 18 尺寸，实际 {len(report.vector.dimensions)}"
    )
    # 交叉校验：所有 needs_review 项含两源值（F5-2）
    for item in report.fusion.cross_check:
        if item.status == "needs_review":
            assert item.vision_value is not None and item.vector_value is not None
            assert item.message
    summary = report.fusion.summary
    assert summary.total == 18
    # P1 语义断言（docs/13 §7.3 conflicted + 低覆盖率分支）
    if summary.conflict > 0:
        assert report.fusion.confidence.verdict == "conflicted"
        assert report.fusion.confidence.level == "low", "Q5A：verdict=conflicted → level=low"
        assert "覆盖率" in report.fusion.confidence.basis
    # coverage 口径（Q2A）：有配对时 ≈ 2/18（0/16/2 形态）；无配对（C-1）时为 null
    if summary.total > 0 and summary.coverage is not None:
        expected_coverage = (summary.matched + summary.conflict) / summary.total
        assert summary.coverage == pytest.approx(expected_coverage)
        if summary.matched == 0 and summary.missing == 16 and summary.conflict == 2:
            assert summary.coverage == pytest.approx(2 / 18)
    else:
        assert summary.coverage is None


def test_real_fusion_dxf_direct(services: tuple[bool, str], oda: OdaConverterAdapter) -> None:
    """REAL-23~24 真连：自产中文 DXF 直通（不依赖 ODA）→ 双路融合。

    复用 M1/M2 自产样本做融合链路验证（VectorService 真连 ezdxf，
    VisionService 真连渲染 + MinerU + Ollama）。
    """
    svc = _build_service()
    dxf = GENERATED_DIR / "render_chinese.dxf"
    report = svc.analyze(dxf, mode="auto", dxf_path=dxf)
    assert report.degraded.degraded is False, (
        f"render_chinese.dxf 融合分析不应降级：{report.degraded.model_dump()}"
    )
    assert report.vision is not None and report.vector is not None and report.fusion is not None
