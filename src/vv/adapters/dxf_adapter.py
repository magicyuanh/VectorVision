"""DXF 精确提取 Adapter（M0 骨架：仅接口签名，无业务逻辑）。

契约见 docs/06 §3.2；类图见 docs/05 §3。
封装 ezdxf：加载 DXF + 五类提取器，返回结构化数据对象（models/vector.py）。
M1 实现 load() 与各 extract_*()。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


class EzdxfAdapter:
    """DXF 读取 + 五类提取器（图层/文字/尺寸/块/实体统计）。"""

    def __init__(self, config: Any) -> None:
        """初始化。config 为 EzdxfConfig，M0 不校验。"""
        self.config = config

    def load(self, dxf_path: Path) -> Any:
        """加载 DXF；损坏时用 ezdxf.recover 兜底；仍失败抛 ExtractionError。"""
        raise NotImplementedError("M0 骨架：M1 实现")

    def extract_layers(self, doc: Any) -> list[Any]:
        """提取图层 → list[LayerInfo]。"""
        raise NotImplementedError("M0 骨架：M1 实现")

    def extract_texts(self, doc: Any) -> list[Any]:
        """提取文字 → list[TextInfo]。"""
        raise NotImplementedError("M0 骨架：M1 实现")

    def extract_dimensions(self, doc: Any) -> list[Any]:
        """提取尺寸（核心卖点）→ list[DimInfo]。"""
        raise NotImplementedError("M0 骨架：M1 实现")

    def extract_blocks(self, doc: Any) -> list[Any]:
        """提取块引用 → list[BlockRefInfo]。"""
        raise NotImplementedError("M0 骨架：M1 实现")

    def extract_entity_stats(self, doc: Any) -> Any:
        """提取实体统计/包围盒 → EntityStats。"""
        raise NotImplementedError("M0 骨架：M1 实现")
