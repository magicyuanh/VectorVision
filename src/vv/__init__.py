"""VectorVision (vv)：CAD 图纸读取与理解工具包。

分层架构（docs/05 §1）：调用方(CLI/MCP) → Service 层 → Adapter 层（只留缝）→ 外部资产。
M0 阶段仅提供骨架：版本、CLI 占位、目录占位，不含业务逻辑。
"""

from vv.version import __version__

__all__ = ["__version__"]
