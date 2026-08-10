"""vv.adapters：Adapter 层（只留缝，docs/05 §1.2）。

铁律：Adapter 层只定义稳定契约（方法签名 + 数据对象），Service 层只依赖契约；
内部实现可整体替换，Service 层零改动。M0 阶段各模块仅留接口签名与 docstring，
不实现任何业务逻辑（DWG/DXF/视觉提取逻辑自 M1/M2 起实现）。
M2 新增：render_adapter（RenderAdapter，docs/10 §3.4 D-M3）。
"""

from vv.adapters import dxf_adapter, oda_bridge, render_adapter, vision_adapter

__all__ = ["oda_bridge", "vision_adapter", "dxf_adapter", "render_adapter"]
