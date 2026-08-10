"""FusionService：双路融合 + 交叉校验（M0 骨架占位）。

契约见 docs/06 §4.3（规范位置：services/fusion_service.py）。M3 实现 analyze()/ _cross_validate()：
auto=双路+交叉校验；vision/vector=单路直通（fusion=null）。
交叉校验规则见 docs/06 §6.5。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


class FusionService:
    """双路融合 + 交叉校验 + 置信度。"""

    def __init__(self, vision: Any, vector: Any, config: Any) -> None:
        """vision: VisionService；vector: VectorService；config: FusionConfig。"""
        self.vision = vision
        self.vector = vector
        self.config = config

    def analyze(self, dwg_path: Path, mode: str = "auto") -> Any:
        """双路融合 → DrawingReport（M3 实现）。"""
        raise NotImplementedError("M0 骨架：M3 实现")

    def _cross_validate(self, vision: Any, vector: Any) -> list[Any]:
        """交叉校验：OCR 数字 vs DXF measurement，返回不一致项列表（M3 实现）。"""
        raise NotImplementedError("M0 骨架：M3 实现")
