"""JobManager：编排入口（M0 骨架占位）。

契约见 docs/06 §4.4。M3 实现 run()/get_cache()/_cache_key()/_cleanup_tmp()：
缓存判断 → 转换 → 双路/单路 → 融合 → 落盘 → 清理临时目录。
P1 实现 run_batch()（M0 仅签名占位）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


class JobManager:
    """编排/缓存/进度管理（docs/05 §2.5）。"""

    def __init__(self, oda: Any, vision: Any, vector: Any, fusion: Any, config: Any) -> None:
        """oda: OdaConverterAdapter；vision: VisionService；vector: VectorService；
        fusion: FusionService；config: JobConfig。"""
        self.oda = oda
        self.vision = vision
        self.vector = vector
        self.fusion = fusion
        self.config = config

    def run(self, dwg_path: Path, mode: str = "auto", *, use_cache: bool = True) -> Any:
        """入口：缓存判断 → 转换 → 双路/单路 → 融合 → 落盘 → 清理 → JobResult（M3 实现）。"""
        raise NotImplementedError("M0 骨架：M3 实现")

    def run_batch(self, input_dir: Path, mode: str = "auto", *, concurrency: int = 1) -> list[Any]:
        """P1：批量处理。M0 仅签名占位。"""
        raise NotImplementedError("M0 骨架：P1 实现")

    def get_cache(self, key: str) -> Any | None:
        """读取结果缓存（M3 实现）。"""
        raise NotImplementedError("M0 骨架：M3 实现")

    def _cache_key(self, dwg_path: Path, mode: str) -> str:
        """缓存 key = sha256(路径+mtime+schema_version+mode)（docs/05 §6.1，M3 实现）。"""
        raise NotImplementedError("M0 骨架：M3 实现")

    def _cleanup_tmp(self, tmp_dir: Path) -> None:
        """清理临时目录（M3 实现）。"""
        raise NotImplementedError("M0 骨架：M3 实现")
