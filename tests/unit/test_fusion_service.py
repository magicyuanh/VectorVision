"""FusionService UT（M3 新增，docs/11 §9.2 UT-FS-10~23；收尾补 UT-FS-24~27）。

断言：DrawingReport 顶层结构 / auto 双路并行 / 交叉校验一致·冲突·容差边界·
缺失三态·OCR 无数字短路 / 降级聚合 / 置信度公式与 level / 单路包装 /
manifest 产物清单 / 图类型兜底 / _safe_get 透传。
UT-FS-24~27（C-1 边界增强，REAL-23/24 归因）：Markdown 图片引用数字 / HTML 表格
BOM 非尺寸数字被忽略；表格含尺寸语义数字保留；混合场景只保留真实尺寸文字。
用 Fake 组件（不真连 HTTP/ODA）。
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from vv.config import FusionConfig
from vv.exceptions import OdaNotInstalledError
from vv.models.fusion import CrossCheckSummary, Manifest
from vv.models.report import DrawingReport, VectorReport, VisionReport
from vv.models.vector import DimInfo, Point
from vv.models.vision import Answer, TextSpan
from vv.services.fusion_service import FusionService

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "samples" / "generated"


class FakeVector:
    """假 VectorService：可配置降级/延迟/异常。"""

    def __init__(
        self,
        *,
        dimensions: list[DimInfo] | None = None,
        degraded: bool = False,
        reason: str | None = None,
        delay: float = 0.0,
        raise_oda: bool = False,
        raise_other: bool = False,
    ) -> None:
        self.dimensions = dimensions if dimensions is not None else []
        self.degraded = degraded
        self.reason = reason
        self.delay = delay
        self.raise_oda = raise_oda
        self.raise_other = raise_other
        self.calls: list[tuple[Path, Path | None]] = []
        self.entered = 0
        self.max_concurrent = 0

    def analyze(self, dwg_path: Path, *, dxf_path: Path | None = None) -> VectorReport:
        self.calls.append((dwg_path, dxf_path))
        self.entered += 1
        self.max_concurrent = max(self.max_concurrent, 1)
        if self.raise_oda:
            raise OdaNotInstalledError()
        if self.raise_other:
            raise RuntimeError("模拟 vector 路未预期异常")
        if self.delay:
            time.sleep(self.delay)
        report = VectorReport(dimensions=self.dimensions)
        if self.degraded:
            report.degraded.degraded = True
            report.degraded.reason = self.reason or "dxf_empty"
            report.degraded.detail = "模拟矢量路降级"
        return report


class FakeVision:
    """假 VisionService：可配置降级/annotations/answer/延迟/异常。"""

    def __init__(
        self,
        *,
        annotations: list[TextSpan] | None = None,
        answer_text: str = "",
        title_block: dict[str, str] | None = None,
        degraded: bool = False,
        reason: str | None = None,
        delay: float = 0.0,
        raise_oda: bool = False,
        raise_other: bool = False,
    ) -> None:
        self.annotations = annotations if annotations is not None else []
        self.answer_text = answer_text
        self.title_block = title_block if title_block is not None else {}
        self.degraded = degraded
        self.reason = reason
        self.delay = delay
        self.raise_oda = raise_oda
        self.raise_other = raise_other
        self.calls: list[tuple[Path, Path | None]] = []
        self.entered = 0
        self.max_concurrent = 0

    def analyze(self, dwg_path: Path, *, dxf_path: Path | None = None) -> VisionReport:
        self.calls.append((dwg_path, dxf_path))
        self.entered += 1
        self.max_concurrent = max(self.max_concurrent, 1)
        if self.raise_oda:
            raise OdaNotInstalledError()
        if self.raise_other:
            raise RuntimeError("模拟 vision 路未预期异常")
        if self.delay:
            time.sleep(self.delay)
        report = VisionReport(
            annotations=self.annotations,
            answer=Answer(
                question="q",
                text=self.answer_text,
                title_block=self.title_block,
                model="qwen3-vl:30b",
            ),
        )
        if self.degraded:
            report.degraded.degraded = True
            report.degraded.reason = self.reason or "mineru_unavailable"
            report.degraded.detail = "模拟视觉路降级"
        return report


def _dim(measurement: float, handle: str = "AB") -> DimInfo:
    return DimInfo(
        measurement=measurement,
        dim_text="<>",
        dim_type="linear",
        def_point=Point(x=0, y=0),
        layer="尺寸",
        handle=handle,
    )


def _ocr(text: str) -> TextSpan:
    return TextSpan(text=text, page=1, source="vision_ocr")


def _dwg() -> Path:
    """可用的 DXF 样本（meta 计算用真实文件）。"""
    return SAMPLES_DIR / "mech_part.dxf"


def _service(
    vision: FakeVision | None = None,
    vector: FakeVector | None = None,
    config: FusionConfig | None = None,
) -> FusionService:
    return FusionService(
        vision=vision if vision is not None else FakeVision(),
        vector=vector if vector is not None else FakeVector(),
        config=config if config is not None else FusionConfig(),
    )


def test_ut_fs_10_drawing_report_top_structure() -> None:
    """UT-FS-10 DrawingReport 顶层结构：schemaVersion/meta/mode/manifest/
    degraded/drawingType/vision/vector/fusion 齐全；camelCase。"""
    svc = _service(
        vision=FakeVision(annotations=[_ocr("67")], answer_text="这是一张零件图"),
        vector=FakeVector(dimensions=[_dim(67.0)]),
    )
    report = svc.analyze(_dwg(), mode="auto", output_dir=_dwg().parent)
    assert isinstance(report, DrawingReport)
    raw = report.model_dump_json(by_alias=True, indent=2)
    data = json.loads(raw)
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
    assert data["schemaVersion"] == "2.1.0"
    assert data["mode"] == "auto"
    assert data["meta"]["sha256"]
    assert "schema_version" not in raw
    assert "drawing_type" not in raw


def test_ut_fs_11_auto_both_parallel() -> None:
    """UT-FS-11 auto 双路并行：两 Service 均被调；并行（慢路 0.3s 总耗时 < 0.5s）。"""
    vision = FakeVision(annotations=[_ocr("67")], answer_text="零件图", delay=0.3)
    vector = FakeVector(dimensions=[_dim(67.0)], delay=0.3)
    svc = _service(vision=vision, vector=vector)
    start = time.monotonic()
    report = svc.analyze(_dwg(), mode="auto")
    elapsed = time.monotonic() - start
    assert vision.calls and vector.calls  # 两 Service 均被调
    assert elapsed < 0.55, f"双路应并行（{elapsed:.3f}s 接近单路 0.3s）"
    assert report.fusion is not None


def test_ut_fs_12_cross_validate_consistent() -> None:
    """UT-FS-12 交叉校验一致：OCR 数字=measurement → summary.matched 递增；不入 crossCheck 表。"""
    svc = _service(
        vision=FakeVision(annotations=[_ocr("67"), _ocr("30")]),
        vector=FakeVector(dimensions=[_dim(67.0, "A1"), _dim(30.0, "A2")]),
    )
    report = svc.analyze(_dwg(), mode="auto")
    assert report.fusion is not None
    assert report.fusion.summary.matched == 2
    assert report.fusion.summary.missing == 0
    assert report.fusion.summary.conflict == 0
    assert report.fusion.summary.total == 2
    assert report.fusion.cross_check == []  # 一致项不入表
    assert any("2 项尺寸数值交叉一致" in n for n in report.fusion.notes)


def test_ut_fs_13_cross_validate_conflict() -> None:
    """UT-FS-13 交叉校验冲突：OCR 12.5 vs DXF 12.8 → needs_review 含两源值+delta+message。"""
    svc = _service(
        vision=FakeVision(annotations=[_ocr("12.5")]),
        vector=FakeVector(dimensions=[_dim(12.8, "B1")]),
    )
    report = svc.analyze(_dwg(), mode="auto")
    assert report.fusion is not None
    assert report.fusion.summary.conflict == 1
    assert report.fusion.summary.matched == 0
    item = report.fusion.cross_check[0]
    assert item.status == "needs_review"
    assert item.key == "dim:handle=B1"
    assert item.vision_value == "12.5"
    assert item.vector_value == 12.8
    assert item.delta is not None and abs(item.delta - (-0.3)) < 1e-9
    assert "12.5" in item.message and "12.8" in item.message


def test_ut_fs_14_tolerance_boundary() -> None:
    """UT-FS-14 容差边界：abs=0.01 判一致；0.011 判冲突（D-M14 abs≤0.01）。"""
    # abs=0.01 → 一致
    svc = _service(
        vision=FakeVision(annotations=[_ocr("67.01")]),
        vector=FakeVector(dimensions=[_dim(67.0)]),
    )
    report = svc.analyze(_dwg(), mode="auto")
    assert report.fusion is not None
    assert report.fusion.summary.matched == 1
    assert report.fusion.summary.conflict == 0
    # abs=0.011 → 冲突
    svc2 = _service(
        vision=FakeVision(annotations=[_ocr("67.011")]),
        vector=FakeVector(dimensions=[_dim(67.0)]),
    )
    report2 = svc2.analyze(_dwg(), mode="auto")
    assert report2.fusion is not None
    assert report2.fusion.summary.conflict == 1
    assert report2.fusion.cross_check[0].status == "needs_review"


def test_ut_fs_15_missing_three_states() -> None:
    """UT-FS-15 缺失三态：vector 有尺寸 OCR 无 → vector_only；OCR 有数字 vector 无 → vision_only。"""
    # vector_only：DXF 有尺寸、OCR 无对应数字（OCR 有其它数字但全部被配对）
    svc = _service(
        vision=FakeVision(annotations=[_ocr("30")]),
        vector=FakeVector(dimensions=[_dim(30.0, "A1"), _dim(99.0, "A2")]),
    )
    report = svc.analyze(_dwg(), mode="auto")
    assert report.fusion is not None
    statuses = {item.key: item.status for item in report.fusion.cross_check}
    assert statuses.get("dim:handle=A2") == "vector_only"
    assert report.fusion.summary.missing == 1
    # vision_only：OCR 有数字、vector 无对应尺寸（全部 dim 已配对后剩余）
    svc2 = _service(
        vision=FakeVision(annotations=[_ocr("30"), _ocr("5")]),
        vector=FakeVector(dimensions=[_dim(30.0)]),
    )
    report2 = svc2.analyze(_dwg(), mode="auto")
    assert report2.fusion is not None
    vision_only_items = [
        item for item in report2.fusion.cross_check if item.status == "vision_only"
    ]
    assert vision_only_items, "剩余 OCR 数字应为 vision_only"
    assert vision_only_items[0].key.startswith("ocr:")
    assert report2.fusion.summary.missing == 1


def test_ut_fs_16_ocr_no_digit_short_circuit() -> None:
    """UT-FS-16 OCR 无数字短路：annotations 空 → crossCheck=[] + notes 注明 + confidence 中性（C-1）。"""
    svc = _service(
        vision=FakeVision(annotations=[_ocr("技术要求")]),  # 无数字
        vector=FakeVector(dimensions=[_dim(67.0)]),
    )
    report = svc.analyze(_dwg(), mode="auto")
    assert report.fusion is not None
    assert report.fusion.cross_check == []
    assert report.fusion.summary.matched == 0
    assert report.fusion.summary.total == 0
    assert any("OCR 无数字可读" in n for n in report.fusion.notes)
    assert any("以路径 B 为准" in n for n in report.fusion.notes)
    assert report.fusion.confidence.overall == 0.5
    assert report.fusion.confidence.level == "medium"


def test_ut_fs_17_vision_degraded_skip_check() -> None:
    """UT-FS-17 视觉路降级跳过校验：notes 注明 + fallbackMode=vector_only；vector 完整。"""
    svc = _service(
        vision=FakeVision(degraded=True, reason="mineru_unavailable"),
        vector=FakeVector(dimensions=[_dim(67.0)]),
    )
    report = svc.analyze(_dwg(), mode="auto")
    assert report.degraded.degraded is True
    assert report.degraded.fallback_mode == "vector_only"
    assert report.vector is not None and len(report.vector.dimensions) == 1
    assert report.fusion is not None
    assert report.fusion.cross_check == []
    assert any("视觉路降级" in n for n in report.fusion.notes)
    assert report.fusion.confidence.overall == 0.5


def test_ut_fs_18_vector_degraded_skip_check() -> None:
    """UT-FS-18 矢量路降级跳过校验：对称；fallbackMode=vision_only。"""
    svc = _service(
        vision=FakeVision(annotations=[_ocr("67")], answer_text="零件图"),
        vector=FakeVector(degraded=True, reason="dxf_empty"),
    )
    report = svc.analyze(_dwg(), mode="auto")
    assert report.degraded.degraded is True
    assert report.degraded.fallback_mode == "vision_only"
    assert report.vision is not None and report.vision.annotations
    assert report.fusion is not None
    assert any("矢量路降级" in n for n in report.fusion.notes)


def test_ut_fs_19_both_degraded_aggregate() -> None:
    """UT-FS-19 双路降级聚合：degraded=true + detail 聚合两路 + fallbackMode=null。"""
    svc = _service(
        vision=FakeVision(degraded=True, reason="mineru_unavailable"),
        vector=FakeVector(degraded=True, reason="dxf_empty"),
    )
    report = svc.analyze(_dwg(), mode="auto")
    assert report.degraded.degraded is True
    assert report.degraded.fallback_mode is None
    assert report.degraded.detail and "模拟视觉路降级" in report.degraded.detail
    assert "模拟矢量路降级" in report.degraded.detail
    assert report.fusion is not None
    assert any("双路均降级" in n for n in report.fusion.notes)
    assert report.fusion.confidence.overall == 0.5


@pytest.mark.parametrize(
    ("matched", "conflict", "expected_overall", "expected_level"),
    [
        (9, 0, 1.0, "high"),
        (4, 1, 0.9, "low"),  # Q5A：conflict>0 → conflicted → level=low
        (3, 2, 0.8, "low"),  # Q5A 联动（原 high → low）
        (1, 1, 0.75, "low"),  # Q5A 联动（原 medium → low）
        (0, 2, 0.5, "low"),  # Q5A 联动（原 medium → low；overall 公式不动）
    ],
)
def test_ut_fs_20_confidence_formula(
    matched: int, conflict: int, expected_overall: float, expected_level: str
) -> None:
    """UT-FS-20 置信度公式与 level：0.5+0.5×一致比例（公式不动）+ Q5A level 联动。

    经 FusionService.analyze 全链路验证（构造 OCR/DXF 配对组合，读取 fusion.confidence）。
    P1（docs/13 D-P4/Q5A）：conflict>0 → verdict=conflicted → level 强制 "low"；
    overall 仍按 D-M16 公式（断言不破坏原公式）。
    """
    # 构造 matched+conflict 个 dimension，全部与 OCR 配对：前 matched 个一致，后 conflict 个冲突
    annotations: list[TextSpan] = []
    dimensions: list[DimInfo] = []
    for i in range(matched):
        v = 10.0 + i
        annotations.append(_ocr(f"{v}"))
        dimensions.append(_dim(v, f"M{i}"))
    for i in range(conflict):
        v = 100.0 + i
        annotations.append(_ocr(f"{v}"))
        dimensions.append(_dim(v + 0.5, f"C{i}"))  # 冲突：+0.5 > 0.01
    svc = _service(
        vision=FakeVision(annotations=annotations), vector=FakeVector(dimensions=dimensions)
    )
    report = svc.analyze(_dwg(), mode="auto")
    assert report.fusion is not None
    assert report.fusion.summary.matched == matched
    assert report.fusion.summary.conflict == conflict
    conf = report.fusion.confidence
    assert conf.overall == pytest.approx(expected_overall)
    assert conf.level == expected_level
    assert "双源" in conf.basis
    # P1：verdict 语义正确（D-P3）
    assert conf.verdict == ("conflicted" if conflict > 0 else "consistent")


def test_ut_fs_21_single_mode_wrapping() -> None:
    """UT-FS-21 单路模式包装：vision/vector 单路 → DrawingReport 对应块有值、另一块 null、fusion null。"""
    # vision 单路
    svc = _service(
        vision=FakeVision(annotations=[_ocr("67")], answer_text="零件图"),
        vector=FakeVector(dimensions=[_dim(67.0)]),
    )
    report = svc.analyze(_dwg(), mode="vision")
    assert report.vision is not None
    assert report.vector is None
    assert report.fusion is None
    assert report.mode == "vision"
    # vector 单路
    report2 = svc.analyze(_dwg(), mode="vector")
    assert report2.vector is not None
    assert report2.vision is None
    assert report2.fusion is None
    assert report2.mode == "vector"


def test_ut_fs_22_manifest_artifacts() -> None:
    """UT-FS-22 manifest 产物清单：artifacts 含双路条目（source/count/note）。"""
    svc = _service(
        vision=FakeVision(
            annotations=[_ocr("67"), _ocr("30")],
            answer_text="零件图",
            title_block={"图号": "FL-001"},
        ),
        vector=FakeVector(dimensions=[_dim(67.0), _dim(30.0)]),
    )
    report = svc.analyze(_dwg(), mode="auto")
    manifest = report.manifest
    assert isinstance(manifest, Manifest)
    assert manifest.schema_version == "2.1.0"
    assert manifest.generated_at
    kinds = {a.kind for a in manifest.artifacts}
    assert "source" in kinds
    assert "vector_report" in kinds
    assert "ocr_annotations" in kinds
    assert "vision_answer" in kinds
    assert "cross_check" in kinds
    vector_artifact = next(a for a in manifest.artifacts if a.kind == "vector_report")
    assert vector_artifact.count == 2
    assert vector_artifact.source == "vector"


@pytest.mark.parametrize(
    ("answer_text", "expected"),
    [
        ('{"drawingType": "装配图", "title": "xxx"}', "装配图"),
        ('{"图类型": "电气图"}', "电气图"),
        ('{"type": "零件图"}', "零件图"),
        ("这是一张装配图，主要结构……", "装配图"),
        ("轴类零件，长 120mm", "轴类"),
        ("没有明确类型标记的普通回答", "unknown"),
        ("", "unknown"),
    ],
)
def test_ut_fs_23_drawing_type_fallback(answer_text: str, expected: str) -> None:
    """UT-FS-23 图类型兜底：JSON 字段/关键词匹配/"unknown" 三态（C-2，D-M23）。"""
    svc = _service(
        vision=FakeVision(annotations=[_ocr("67")], answer_text=answer_text),
        vector=FakeVector(dimensions=[_dim(67.0)]),
    )
    report = svc.analyze(_dwg(), mode="auto")
    assert report.drawing_type == expected


def test_safe_get_oda_raises() -> None:
    """_safe_get：OdaNotInstalledError 透传（CLI 退出码 2，D-M24）。"""
    svc = _service(vector=FakeVector(raise_oda=True), vision=FakeVision())
    with pytest.raises(OdaNotInstalledError):
        svc.analyze(_dwg(), mode="auto")


def test_safe_get_other_exception_degrades() -> None:
    """_safe_get：意外异常转降级（vector_service_unavailable / vision_service_unavailable，M3 新增 reason）。"""
    # vector 路意外异常
    svc = _service(vector=FakeVector(raise_other=True), vision=FakeVision())
    report = svc.analyze(_dwg(), mode="auto")
    assert report.vector is not None
    assert report.vector.degraded.degraded is True
    assert report.vector.degraded.reason == "vector_service_unavailable"
    # vision 路意外异常
    svc2 = _service(vector=FakeVector(), vision=FakeVision(raise_other=True))
    report2 = svc2.analyze(_dwg(), mode="auto")
    assert report2.vision is not None
    assert report2.vision.degraded.degraded is True
    assert report2.vision.degraded.reason == "vision_service_unavailable"


def test_fusion_mode_equals_auto() -> None:
    """D-M18/Q2：--mode fusion 与 auto 执行等价（mode 字段如实记录请求值）。"""
    svc = _service(
        vision=FakeVision(annotations=[_ocr("67")], answer_text="零件图"),
        vector=FakeVector(dimensions=[_dim(67.0)]),
    )
    report = svc.analyze(_dwg(), mode="fusion")
    assert report.mode == "fusion"
    assert report.fusion is not None
    assert report.fusion.summary.matched == 1
    assert report.vision is not None and report.vector is not None


def test_meta_file_relative_and_sha256() -> None:
    """meta.file 相对输出目录 + sha256 有值 + include_absolute_path 控制 absolutePath。"""
    svc = _service()
    report = svc.analyze(_dwg(), mode="vector", output_dir=_dwg().parent)
    assert report.meta.file == "mech_part.dxf"
    assert report.meta.sha256
    assert report.meta.absolute_path is None
    report2 = svc.analyze(_dwg(), mode="vector", include_absolute_path=True)
    assert report2.meta.absolute_path
    assert report2.meta.file == "mech_part.dxf"  # 无 output_dir 时退化为文件名


def test_unknown_mode_raises() -> None:
    """未知模式 → ValueError。"""
    svc = _service()
    with pytest.raises(ValueError):
        svc.analyze(_dwg(), mode="bogus")


def test_cross_validate_direct_returns_tuple() -> None:
    """_cross_validate 返回 (items, summary) 元组（docs/11 §1.1 签名）。"""
    svc = _service(
        vision=FakeVision(annotations=[_ocr("67"), _ocr("12.5")]),
        vector=FakeVector(dimensions=[_dim(67.0), _dim(12.8)]),
    )
    vision_report = svc.vision.analyze(_dwg(), dxf_path=_dwg())
    vector_report = svc.vector.analyze(_dwg(), dxf_path=_dwg())
    items, summary = svc._cross_validate(vision_report, vector_report)
    assert isinstance(items, list)
    assert isinstance(summary, CrossCheckSummary)
    assert summary.matched == 1
    assert summary.conflict == 1


def test_cross_check_disabled() -> None:
    """crosscheck.enabled=false → 跳过交叉校验，notes 注明（docs/11 D-M25 配置语义）。"""
    svc = _service(
        vision=FakeVision(annotations=[_ocr("67")], answer_text="零件图"),
        vector=FakeVector(dimensions=[_dim(67.0)]),
        config=FusionConfig(
            cross_check=FusionConfig().cross_check.model_copy(update={"enabled": False})
        ),
    )
    report = svc.analyze(_dwg(), mode="auto")
    assert report.fusion is not None
    assert report.fusion.cross_check == []
    assert any("交叉校验已关闭" in n for n in report.fusion.notes)
    assert report.fusion.confidence.overall == 0.5


def test_ut_fs_24_markdown_image_ref_ignored() -> None:
    """UT-FS-24 C-1 边界增强：Markdown 图片引用数字（图片哈希）不参与配对。

    REAL-23 轴.dwg 归因：MinerU 整页图像输出 `![](images/<sha256>.jpg)`，
    哈希数字被正则当 OCR 尺寸 → 6 needs_review + 0.0% 一致率误报。
    现在应过滤 → 无 token → D-M22 短路（crossCheck=[] + notes 注明）。
    """
    md = "![](images/9f2c1d3e4a5b6c7d8e9f0a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d.jpg)"
    svc = _service(
        vision=FakeVision(annotations=[_ocr(md)]),
        vector=FakeVector(dimensions=[_dim(67.0, "A1"), _dim(30.0, "A2")]),
    )
    report = svc.analyze(_dwg(), mode="auto")
    assert report.fusion is not None
    assert report.fusion.cross_check == []
    assert report.fusion.summary.matched == 0
    assert report.fusion.summary.missing == 0
    assert report.fusion.summary.conflict == 0
    assert report.fusion.summary.total == 0
    # notes 注明「以路径 B 为准」（D-M22），且区分「有值但全被过滤」
    assert any("以路径 B 为准" in n for n in report.fusion.notes)
    assert any("图片引用" in n for n in report.fusion.notes)
    assert report.fusion.confidence.overall == 0.5


def test_ut_fs_25_html_table_bom_numbers_ignored() -> None:
    """UT-FS-25 C-1 边界增强：HTML 表格非尺寸数字（BOM 序号/材料牌号）不参与配对。

    REAL-24 压力机整机.dwg 归因：BOM 明细栏 HTML（序号 1/2/3、材料 45#/40Cr/6206CE）
    被当尺寸数字 → 18 needs_review + 354 vision_only 噪音。表格含尺寸语义上下文
    （mm/直径符号/公差）的数字保留，其余忽略。
    """
    table = (
        "<table><thead><tr><th>序号</th><th>名称</th><th>材料</th><th>数量</th></tr></thead>"
        "<tbody>"
        "<tr><td>1</td><td>底座</td><td>45#</td><td>2</td></tr>"
        "<tr><td>2</td><td>主轴</td><td>40Cr</td><td>1</td></tr>"
        "<tr><td>3</td><td>轴承</td><td>6206CE</td><td>4</td></tr>"
        "</tbody></table>"
    )
    svc = _service(
        vision=FakeVision(annotations=[_ocr(table)]),
        vector=FakeVector(dimensions=[_dim(67.0, "A1"), _dim(30.0, "A2")]),
    )
    report = svc.analyze(_dwg(), mode="auto")
    assert report.fusion is not None
    assert report.fusion.cross_check == []
    assert report.fusion.summary.matched == 0
    assert report.fusion.summary.missing == 0
    assert report.fusion.summary.conflict == 0
    assert any("以路径 B 为准" in n for n in report.fusion.notes)
    assert any("表格" in n for n in report.fusion.notes)
    assert report.fusion.confidence.overall == 0.5


def test_ut_fs_26_table_size_semantic_numbers_kept() -> None:
    """UT-FS-26 C-1 边界增强：HTML 表格内含尺寸语义的数字保留（含 mm/直径符号）。

    规则：表格单元格文本含 mm/㎜/毫米/直径符号 øØφΦ/公差 ±/螺纹 M\d → 视为真实尺寸
    数字保留参与配对；否则（序号/材料牌号/数量）忽略。
    """
    table = (
        "<table><tbody>"
        "<tr><td>1</td><td>轴径</td><td>ø67mm</td><td>2</td></tr>"
        "<tr><td>2</td><td>长度</td><td>30±0.05</td><td>1</td></tr>"
        "</tbody></table>"
    )
    svc = _service(
        vision=FakeVision(annotations=[_ocr(table)]),
        vector=FakeVector(dimensions=[_dim(67.0, "A1"), _dim(30.0, "A2")]),
    )
    report = svc.analyze(_dwg(), mode="auto")
    assert report.fusion is not None
    assert report.fusion.summary.matched == 2
    assert report.fusion.summary.missing == 0
    assert report.fusion.summary.conflict == 0
    assert report.fusion.cross_check == []  # 全部一致 → 不入表
    assert any("2 项尺寸数值交叉一致" in n for n in report.fusion.notes)


def test_ut_fs_27_mixed_image_ref_and_real_text() -> None:
    """UT-FS-27 C-1 边界增强：图片引用 + 真实尺寸文字混合 → 只保留真实文字数字。

    轴.dwg 修复后预期：图片引用被过滤，真实尺寸文字（如 67）仍参与配对。
    """
    md = (
        "![](images/abc123def456.jpg)\n"
        "轴类零件图\n"
        "关键尺寸：67mm、30mm\n"
    )
    svc = _service(
        vision=FakeVision(annotations=[_ocr(md)]),
        vector=FakeVector(dimensions=[_dim(67.0, "A1"), _dim(30.0, "A2")]),
    )
    report = svc.analyze(_dwg(), mode="auto")
    assert report.fusion is not None
    assert report.fusion.summary.matched == 2
    assert report.fusion.summary.missing == 0
    assert report.fusion.summary.conflict == 0
    assert report.fusion.cross_check == []
    assert any("2 项尺寸数值交叉一致" in n for n in report.fusion.notes)


def test_ut_fs_28_coverage_calculation() -> None:
    """UT-FS-28 coverage 计算（docs/13 §7.2）：(matched+conflict)/total。

    场景①：matched=6/missing=2/conflict=2 → coverage=8/10=0.8；
    场景②：matched=0/missing=16/conflict=2 → coverage=2/18≈0.111（压力机整机形态）。
    """
    # 场景①：6 一致 2 缺失 2 冲突（共 10 项）
    annotations: list[TextSpan] = []
    dimensions: list[DimInfo] = []
    for i in range(6):
        v = 10.0 + i
        annotations.append(_ocr(f"{v}"))
        dimensions.append(_dim(v, f"M{i}"))
    for i in range(2):
        v = 100.0 + i
        annotations.append(_ocr(f"{v}"))
        dimensions.append(_dim(v + 0.5, f"C{i}"))  # 冲突 +0.5
    # 2 个 vector-only 缺失（OCR 无对应数字）
    for i in range(2):
        dimensions.append(_dim(500.0 + i, f"V{i}"))
    svc = _service(
        vision=FakeVision(annotations=annotations), vector=FakeVector(dimensions=dimensions)
    )
    report = svc.analyze(_dwg(), mode="auto")
    assert report.fusion is not None
    summary = report.fusion.summary
    assert summary.matched == 6
    assert summary.missing == 2
    assert summary.conflict == 2
    assert summary.total == 10
    assert summary.coverage == pytest.approx(0.8)
    assert report.fusion.confidence.verdict == "conflicted"

    # 场景②：0 一致 16 缺失 2 冲突（18 项，压力机整机形态）→ coverage=2/18≈0.111
    svc2 = _service(
        vision=FakeVision(annotations=[_ocr("12.5")]),
        vector=FakeVector(
            dimensions=[_dim(12.8, "C0")]
            + [_dim(1000.0 + i, f"V{i}") for i in range(16)]
            + [_dim(0.1 + i, f"X{i}") for i in range(1)]
        ),
    )
    # OCR 只有一个数字 12.5，与 12.8 冲突；其余 17 项 vector_only
    report2 = svc2.analyze(_dwg(), mode="auto")
    assert report2.fusion is not None
    s2 = report2.fusion.summary
    assert s2.matched == 0
    assert s2.missing == 17
    assert s2.conflict == 1
    assert s2.total == 18
    assert s2.coverage == pytest.approx(1 / 18)

    # 直接用模型层验证 0/16/2 → 0.111（同 docs/13 §7.2 数字）
    s3 = CrossCheckSummary(matched=0, missing=16, conflict=2)
    assert s3.total == 18
    assert s3.coverage == pytest.approx(2 / 18)


def test_ut_fs_29_verdict_consistent() -> None:
    """UT-FS-29 verdict=consistent：pairs>0 且 conflict=0 → consistent；level 按公式（high/medium）。"""
    # 全一致 → overall=1.0 high + consistent
    svc = _service(
        vision=FakeVision(annotations=[_ocr("67"), _ocr("30")]),
        vector=FakeVector(dimensions=[_dim(67.0, "A1"), _dim(30.0, "A2")]),
    )
    report = svc.analyze(_dwg(), mode="auto")
    assert report.fusion is not None
    conf = report.fusion.confidence
    assert conf.verdict == "consistent"
    assert conf.level == "high"
    assert conf.overall == pytest.approx(1.0)
    assert report.fusion.summary.coverage == pytest.approx(1.0)


def test_ut_fs_30_verdict_conflicted() -> None:
    """UT-FS-30 verdict=conflicted：matched=0/conflict=2 → conflicted + level=low（Q5A）+ basis 含覆盖率。"""
    svc = _service(
        vision=FakeVision(annotations=[_ocr("12.5"), _ocr("30.5")]),
        vector=FakeVector(dimensions=[_dim(12.8, "B1"), _dim(30.0, "B2")]),
    )
    report = svc.analyze(_dwg(), mode="auto")
    assert report.fusion is not None
    summary = report.fusion.summary
    assert summary.matched == 0
    assert summary.conflict == 2
    conf = report.fusion.confidence
    assert conf.verdict == "conflicted"
    # Q5A：level 联动 low（overall 公式不动 = 0.5）
    assert conf.level == "low"
    assert conf.overall == pytest.approx(0.5)
    # basis 含覆盖率（D-P5）
    assert "覆盖率" in conf.basis
    assert "可配对" in conf.basis


def test_ut_fs_31_verdict_unverifiable_no_pairs() -> None:
    """UT-FS-31 verdict=unverifiable（无配对）：C-1 短路 0/0/0 → unverifiable + coverage=null + 0.5 medium + notes。"""
    svc = _service(
        vision=FakeVision(annotations=[_ocr("技术要求")]),  # 无数字 → C-1 短路
        vector=FakeVector(dimensions=[_dim(67.0)]),
    )
    report = svc.analyze(_dwg(), mode="auto")
    assert report.fusion is not None
    assert report.fusion.cross_check == []
    summary = report.fusion.summary
    assert (summary.matched, summary.missing, summary.conflict, summary.total) == (0, 0, 0, 0)
    assert summary.coverage is None
    conf = report.fusion.confidence
    assert conf.verdict == "unverifiable"
    assert conf.overall == 0.5
    assert conf.level == "medium"
    assert any("OCR 无数字可读" in n for n in report.fusion.notes)
    assert any("以路径 B 为准" in n for n in report.fusion.notes)
    # O8 序列化：coverage 输出 null 不省略键
    data = json.loads(report.model_dump_json(by_alias=True))
    assert data["fusion"]["summary"]["coverage"] is None
    assert "coverage" in data["fusion"]["summary"]


def test_ut_fs_32_verdict_unverifiable_degraded() -> None:
    """UT-FS-32 verdict=unverifiable（降级）：单路降级 → unverifiable + basis=降级说明。"""
    svc = _service(
        vision=FakeVision(degraded=True, reason="mineru_unavailable"),
        vector=FakeVector(dimensions=[_dim(67.0)]),
    )
    report = svc.analyze(_dwg(), mode="auto")
    assert report.fusion is not None
    conf = report.fusion.confidence
    assert conf.verdict == "unverifiable"
    assert conf.overall == 0.5
    assert conf.level == "medium"
    assert "视觉路降级" in conf.basis
    # 校验关闭同样 unverifiable
    svc2 = _service(
        vision=FakeVision(annotations=[_ocr("67")]),
        vector=FakeVector(dimensions=[_dim(67.0)]),
        config=FusionConfig(
            cross_check=FusionConfig().cross_check.model_copy(update={"enabled": False})
        ),
    )
    report2 = svc2.analyze(_dwg(), mode="auto")
    assert report2.fusion is not None
    assert report2.fusion.confidence.verdict == "unverifiable"
    assert "交叉校验已关闭" in report2.fusion.confidence.basis


def test_ut_fs_33_coverage_null_total_zero() -> None:
    """UT-FS-33 coverage=null（total=0）：序列化 null 不省略键（O8，docs/13 §7.2）。"""
    summary = CrossCheckSummary()
    assert summary.total == 0
    assert summary.coverage is None
    raw = summary.model_dump_json(by_alias=True)
    data = json.loads(raw)
    assert "coverage" in data and data["coverage"] is None
    assert "total" in data and data["total"] == 0
