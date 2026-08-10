"""渲染管线 Adapter（M2 新增，docs/10 §1.1 / §3.4 D-M2/D-M3）。

封装 ezdxf `drawing` add-on + matplotlib：同一 Figure 双导出 PNG+PDF——
PNG 喂 qwen3-vl 视觉语义、PDF 喂 MinerU 版面/OCR（零新增 PDF→PNG 切片依赖）。

职责边界（docs/10 §1.1）：
- 只渲 ModelSpace（`layout` 参数缝：modelspace 唯一取值，多布局 P2 预留，Q3 用户拍板）；
- 空图/损坏 → 抛 `RenderError`（Service 层转降级 reason=render_failed）；
- `is_available()` 检测 matplotlib 可导入（缺失返回 False 不抛）；
- 内部实现可整体替换（TrueView 备选），Service 层零改动（05「Adapter 只留缝」）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import ezdxf
import ezdxf.recover
from ezdxf.filemanagement import readfile
from ezdxf.lldxf.const import DXFError, DXFStructureError

from vv.config import RenderConfig
from vv.exceptions import RenderError
from vv.models.common import CamelModel

# 渲染输出文件名：<stem>.png / <stem>.pdf（docs/10 §7 第 1 条）。
_PNG_SUFFIX = ".png"
_PDF_SUFFIX = ".pdf"


class RenderResult(CamelModel):
    """渲染产物（Adapter 内部契约，不跨 Service 之外；docs/10 §3.4）。"""

    png_path: Path
    pdf_path: Path


class RenderAdapter:
    """ezdxf drawing add-on + matplotlib 渲染 DXF → PNG + PDF 双产物。"""

    def __init__(self, config: RenderConfig | None = None) -> None:
        """初始化。config 为 RenderConfig（docs/10 §3.2）。"""
        self.config = config if config is not None else RenderConfig()

    def is_available(self) -> bool:
        """检测渲染依赖可用（matplotlib 可导入）。不抛异常；缺失时返回 False。"""
        try:
            import matplotlib  # noqa: F401

            return True
        except Exception:
            return False

    def render(self, dxf_path: Path, *, out_dir: Path, layout: str | None = None) -> RenderResult:
        """渲染 DXF → RenderResult(png_path, pdf_path)。

        layout：M2 只支持 "modelspace"（Q3 用户拍板；多布局 P2 预留，其余值抛 RenderError）。
        同一 Figure 双导出：`fig.savefig(png, dpi=config.dpi)` + `fig.savefig(pdf)`，
        保证两路看到同一图面（docs/10 §7 第 1 条）。
        空图（modelspace 无实体）→ 抛 RenderError（Service 转降级 reason=render_failed）。
        """
        dxf_path = Path(dxf_path)
        out_dir = Path(out_dir)
        if not dxf_path.is_file():
            raise RenderError(f"渲染源不存在：{dxf_path}")
        if not self.is_available():
            raise RenderError(
                "matplotlib 未安装，无法渲染（请运行 pip install -e \".[dev]\" 或 "
                "pip install \"matplotlib>=3.8\"）"
            )
        if layout is not None and layout != "modelspace":
            raise RenderError(f"M2 只支持渲 modelspace（多布局 P2 预留），收到 layout={layout!r}")

        doc = self._load_doc(dxf_path)

        # 空图：modelspace 无任何实体 → 无图可渲（docs/10 §1.1 空图/损坏）。
        msp = doc.modelspace()
        entities = list(msp)
        if not entities:
            raise RenderError(f"渲染源为空（modelspace 无任何实体）：{dxf_path}")

        out_dir.mkdir(parents=True, exist_ok=True)
        stem = dxf_path.stem
        png_path = out_dir / f"{stem}{_PNG_SUFFIX}"
        pdf_path = out_dir / f"{stem}{_PDF_SUFFIX}"

        # 延迟导入 matplotlib（is_available 已保证；延迟避免 CLI 无关路径加载开销）。
        import matplotlib

        matplotlib.use("Agg")  # 无显示环境后端（服务/CI 安全）
        import matplotlib.pyplot as plt
        from ezdxf.addons.drawing import Frontend, RenderContext  # type: ignore[attr-defined]
        from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

        # 中文字体配置（Q4 默认 Microsoft YaHei；缺失会出豆腐块，回退默认字体栈）。
        font_name = self.config.font
        try:
            import matplotlib.font_manager as fm

            available = {f.name for f in fm.fontManager.ttflist}
            if font_name and font_name not in available:
                # 字体缺失不致命：回退 matplotlib 默认字体（英文可读，中文可能豆腐块）。
                font_name = ""
        except Exception:
            font_name = ""

        fig = plt.figure()
        try:
            ax = fig.add_axes((0, 0, 1, 1))  # 图幅自适应（docs/10 §1.1）
            if font_name:
                plt.rcParams["font.family"] = font_name
            ctx = RenderContext(doc)
            backend = MatplotlibBackend(ax)
            Frontend(ctx, backend).draw_layout(doc.modelspace())
            fig.savefig(png_path, dpi=self.config.dpi)
            fig.savefig(pdf_path)
        except Exception as exc:
            raise RenderError(f"DXF 渲染失败：{dxf_path}（{exc}）") from exc
        finally:
            plt.close(fig)

        # 产物校验（双产物存在且非空）。
        if not png_path.is_file() or png_path.stat().st_size == 0:
            raise RenderError(f"渲染产物缺失/为空：{png_path}")
        if not pdf_path.is_file() or pdf_path.stat().st_size == 0:
            raise RenderError(f"渲染产物缺失/为空：{pdf_path}")

        return RenderResult(png_path=png_path, pdf_path=pdf_path)

    def _load_doc(self, dxf_path: Path) -> Any:
        """加载 DXF（readfile + recover 兜底，语义对齐 EzdxfAdapter.load，docs/10 §1.1）。

        recover 兜底成功可渲染（recovered 标记不返回——渲染只关心能否出图）；
        仍失败抛 RenderError（Service 转降级 reason=render_failed）。
        """
        try:
            return readfile(str(dxf_path))
        except (DXFStructureError, DXFError, OSError) as read_err:
            try:
                doc, _auditor = ezdxf.recover.readfile(str(dxf_path))
                return doc
            except Exception as recover_err:
                raise RenderError(
                    f"DXF 加载失败：{dxf_path}（readfile: {read_err}; recover: {recover_err}）"
                ) from recover_err
