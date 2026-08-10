"""VisionService：视觉路编排（M0 骨架占位）。

契约见 docs/06 §4.1。M2 实现 analyze()：
确保 PDF（可复用 JobManager 转换产物）→ VisionAdapter → VisionReport；
服务不可用时返回 degraded VisionReport（不抛），除非 strict=True。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


class VisionService:
    """视觉理解编排（路径 A）。"""

    def __init__(self, oda: Any, vision: Any, config: Any) -> None:
        """oda: OdaConverterAdapter；vision: VisionAdapter；config: ServiceConfig。"""
        self.oda = oda
        self.vision = vision
        self.config = config

    def analyze(self, dwg_path: Path, *, pdf_path: Path | None = None) -> Any:
        """视觉路编排 → VisionReport（M2 实现）。"""
        raise NotImplementedError("M0 骨架：M2 实现")

    def _degrade(self, reason: str) -> Any:
        """构造降级 VisionReport（docs/05 §4.5 DegradationInfo）。"""
        raise NotImplementedError("M0 骨架：M2 实现")
