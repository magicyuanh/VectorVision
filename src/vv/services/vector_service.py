"""VectorService：矢量路编排（M0 骨架占位）。

契约见 docs/06 §4.2。M1 实现 analyze()：
确保 DXF → EzdxfAdapter 五提取器 → VectorReport；
DXF 空/无实体时返回 degraded VectorReport（reason=dxf_empty）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


class VectorService:
    """精确提取编排（路径 B）。"""

    def __init__(self, oda: Any, ezdxf: Any, config: Any) -> None:
        """oda: OdaConverterAdapter；ezdxf: EzdxfAdapter；config: ServiceConfig。"""
        self.oda = oda
        self.ezdxf = ezdxf
        self.config = config

    def analyze(self, dwg_path: Path, *, dxf_path: Path | None = None) -> Any:
        """矢量路编排 → VectorReport（M1 实现）。"""
        raise NotImplementedError("M0 骨架：M1 实现")

    def _degrade(self, reason: str) -> Any:
        """构造降级 VectorReport（docs/05 §4.5 DegradationInfo）。"""
        raise NotImplementedError("M0 骨架：M1 实现")
