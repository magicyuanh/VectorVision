"""程序化生成 M1/M2 测试样本（tests/samples/generated/，docs/07 §3.1 / docs/09 T05 / docs/10 T02）。

三类 + 空图 + 图片-only + 损坏样本（L1/L2 依赖）：
- mech_part.dxf        机械零件：尺寸/图层/文字/块/实体统计
- assembly_multi.dxf   装配多块：多 INSERT、同名块多引用、ATTRIB
- chinese_annot.dxf    中文标注：中文 TEXT/MTEXT + 中文图层名
- empty.dxf            空图（modelspace 无任何实体 → is_empty=True）
- image_only.dxf       纯图片型（IMAGE-only → is_empty=False，R6）
- corrupt.dxf          损坏样本（截断 → recover 兜底 / ExtractionError）

M2 渲染样本（docs/10 T02 UT-REN-01~05 载体）：
- render_chinese.dxf   中文标注渲染样本：中文 TEXT/MTEXT + 标题栏关键项（渲染双产物/中文字体断言）

用法：python tests/samples/make_samples.py [--force]
输出：tests/samples/generated/*.dxf（UTF-8 无 BOM、LF、indent 不适用——DXF 二进制语义由 ezdxf 保证）
"""

from __future__ import annotations

import argparse
from pathlib import Path

import ezdxf

GENERATED_DIR = Path(__file__).resolve().parent / "generated"


def build_mech_part(path: Path) -> None:
    """机械零件：2 尺寸（linear + radius/diameter）、图层、TEXT、INSERT、实体统计。"""
    doc = ezdxf.new("R2018", setup=True)
    msp = doc.modelspace()
    doc.layers.add("轮廓", color=7)
    doc.layers.add("尺寸", color=1)
    doc.layers.add("中心线", color=2)
    frozen = doc.layers.add("冻结层", color=3)
    frozen.freeze()

    # 轮廓
    msp.add_line((0, 0), (100, 0), dxfattribs={"layer": "轮廓"})
    msp.add_line((0, 0), (0, 50), dxfattribs={"layer": "轮廓"})
    msp.add_line((100, 0), (100, 50), dxfattribs={"layer": "轮廓"})
    msp.add_line((0, 50), (100, 50), dxfattribs={"layer": "轮廓"})
    msp.add_circle((30, 25), radius=10, dxfattribs={"layer": "中心线"})

    # 尺寸：linear 67.0 + radius 12.5 + diameter 30.0
    d1 = msp.add_linear_dim(base=(0, -12), p1=(0, 0), p2=(67, 0), dimstyle="EZDXF",
                            dxfattribs={"layer": "尺寸"})
    d1.render()
    msp.add_circle((150, 25), radius=12.5, dxfattribs={"layer": "轮廓"})
    d2 = msp.add_radius_dim(center=(150, 25), radius=12.5, angle=45, dimstyle="EZDXF",
                            dxfattribs={"layer": "尺寸"})
    d2.render()
    msp.add_circle((200, 25), radius=15, dxfattribs={"layer": "轮廓"})
    d3 = msp.add_diameter_dim(center=(200, 25), radius=15, angle=0, dimstyle="EZDXF",
                              dxfattribs={"layer": "尺寸"})
    d3.render()

    # 文字
    msp.add_text("MECH PART", dxfattribs={"layer": "轮廓", "height": 5}).set_placement((5, 55))
    mt = msp.add_mtext("技术说明\\P表面处理{\\C1;红色}", dxfattribs={"layer": "轮廓", "char_height": 3.5})
    mt.set_location((5, 62))

    # 块引用
    block = doc.blocks.new(name="HOLE_M8")
    block.add_circle((0, 0), radius=4)
    msp.add_blockref("HOLE_M8", (10, 10))
    msp.add_blockref("HOLE_M8", (50, 10))

    doc.saveas(path)


def build_assembly_multi(path: Path) -> None:
    """装配多块：3 块名、同名块多引用、ATTRIB 属性表（BOM 雏形 F3-4）。"""
    doc = ezdxf.new("R2018", setup=True)
    msp = doc.modelspace()
    doc.layers.add("装配", color=7)

    for blk_name, radius in (("BOLT_M8", 4), ("NUT_M8", 5), ("WASHER_M8", 6)):
        block = doc.blocks.new(name=blk_name)
        block.add_circle((0, 0), radius=radius)
        if blk_name == "BOLT_M8":
            attdef = block.add_attdef("PART_NO", (0, -2), dxfattribs={"height": 2.0})
            attdef.dxf.align_point = (0, -2)

    for i in range(3):
        ins = msp.add_blockref("BOLT_M8", (i * 20, 0), dxfattribs={"layer": "装配"})
        ins.add_auto_attribs({"PART_NO": f"P-{i}"})
        msp.add_blockref("NUT_M8", (i * 20 + 4, 10), dxfattribs={"layer": "装配"})
        msp.add_blockref("WASHER_M8", (i * 20 + 4, -10), dxfattribs={"layer": "装配"})

    doc.saveas(path)


def build_chinese_annot(path: Path) -> None:
    """中文标注：中文 TEXT/MTEXT + 中文图层名（F3-2 中文不乱码载体）。"""
    doc = ezdxf.new("R2018", setup=True)
    msp = doc.modelspace()
    doc.layers.add("中文标注层", color=1)
    doc.layers.add("标题栏", color=5)

    msp.add_text("压力机 总装图", dxfattribs={"layer": "标题栏", "height": 8}).set_placement((0, 0))
    mt = msp.add_mtext("技术要求：\\P1. 未注圆角 R2\\P2. 表面发黑处理",
                       dxfattribs={"layer": "中文标注层", "char_height": 4})
    mt.set_location((0, -20))
    d = msp.add_linear_dim(base=(0, -40), p1=(0, 0), p2=(120, 0), dimstyle="EZDXF",
                           dxfattribs={"layer": "中文标注层"})
    d.render()

    doc.saveas(path)


def build_empty(path: Path) -> None:
    """空图：modelspace 无任何实体（is_empty=True 降级路径，R6）。"""
    doc = ezdxf.new("R2018", setup=True)
    doc.saveas(path)


def build_image_only(path: Path) -> None:
    """纯图片型：IMAGE-only（is_empty=False 正常输出，R6；03矮柱灯场景）。"""
    doc = ezdxf.new("R2018", setup=True)
    msp = doc.modelspace()
    imgdef = doc.add_image_def(filename="dummy.png", size_in_pixel=(10, 10))
    msp.add_image(image_def=imgdef, insert=(0, 0), size_in_units=(10, 10))
    doc.saveas(path)


def build_corrupt(path: Path, source: Path) -> None:
    """损坏样本：截断 source DXF → recover 兜底 / ExtractionError 路径。"""
    data = source.read_bytes()
    path.write_bytes(data[: len(data) // 2])


def build_render_chinese(path: Path) -> None:
    """M2 渲染样本：中文 TEXT/MTEXT + 标题栏关键项（渲染双产物/中文字体断言载体，docs/10 UT-REN）。"""
    doc = ezdxf.new("R2018", setup=True)
    msp = doc.modelspace()
    doc.layers.add("标题栏", color=5)
    doc.layers.add("标注", color=1)
    doc.layers.add("轮廓", color=7)

    # 轮廓（矩形 + 圆）
    msp.add_line((0, 0), (120, 0), dxfattribs={"layer": "轮廓"})
    msp.add_line((120, 0), (120, 60), dxfattribs={"layer": "轮廓"})
    msp.add_line((120, 60), (0, 60), dxfattribs={"layer": "轮廓"})
    msp.add_line((0, 60), (0, 0), dxfattribs={"layer": "轮廓"})
    msp.add_circle((60, 30), radius=20, dxfattribs={"layer": "轮廓"})

    # 中文标题栏
    msp.add_text("压力机 总装图", dxfattribs={"layer": "标题栏", "height": 10}).set_placement((0, 70))
    msp.add_text("图号 FL-001", dxfattribs={"layer": "标题栏", "height": 5}).set_placement((0, 62))
    msp.add_text("材料 Q235", dxfattribs={"layer": "标题栏", "height": 5}).set_placement((60, 62))
    msp.add_text("比例 1:2", dxfattribs={"layer": "标题栏", "height": 5}).set_placement((0, 57))

    # 中文技术要求
    mt = msp.add_mtext("技术要求：\\P1. 未注圆角 R2\\P2. 表面发黑处理",
                       dxfattribs={"layer": "标注", "char_height": 4})
    mt.set_location((0, -20))

    # 尺寸标注
    d = msp.add_linear_dim(base=(0, -40), p1=(0, 0), p2=(120, 0), dimstyle="EZDXF",
                           dxfattribs={"layer": "标注"})
    d.render()

    doc.saveas(path)


def build_all(force: bool = False) -> list[Path]:
    """生成全部样本（--force 覆盖已存在产物）。"""
    GENERATED_DIR.mkdir(parents=True, exist_ok=True)
    mech = GENERATED_DIR / "mech_part.dxf"
    if force or not mech.exists():
        build_mech_part(mech)
    assembly = GENERATED_DIR / "assembly_multi.dxf"
    if force or not assembly.exists():
        build_assembly_multi(assembly)
    chinese = GENERATED_DIR / "chinese_annot.dxf"
    if force or not chinese.exists():
        build_chinese_annot(chinese)
    empty = GENERATED_DIR / "empty.dxf"
    if force or not empty.exists():
        build_empty(empty)
    image_only = GENERATED_DIR / "image_only.dxf"
    if force or not image_only.exists():
        build_image_only(image_only)
    corrupt = GENERATED_DIR / "corrupt.dxf"
    if force or not corrupt.exists():
        build_corrupt(corrupt, mech)
    render_chinese = GENERATED_DIR / "render_chinese.dxf"
    if force or not render_chinese.exists():
        build_render_chinese(render_chinese)
    return sorted(GENERATED_DIR.glob("*.dxf"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="生成 M1 程序化测试样本")
    parser.add_argument("--force", action="store_true", help="覆盖已存在产物")
    args = parser.parse_args()
    files = build_all(force=args.force)
    for f in files:
        print(f"generated {f}")
    print(f"共 {len(files)} 个样本")
