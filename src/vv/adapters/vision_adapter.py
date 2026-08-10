"""视觉理解 Adapter（M0 骨架：仅接口签名，无业务逻辑）。

契约见 docs/06 §3.3；类图见 docs/05 §3。
薄封装两个 HTTP 调用（MinerU :8000、Ollama :11434），不重复实现双路融合逻辑（docs/05 §2.4）。
M2 实现 understand()/extract_annotations()/check_health() 及内部 _call_mineru/_call_ollama。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


class VisionAdapter:
    """MinerU + Ollama(Qwen3-VL) 薄封装。"""

    def __init__(self, config: Any) -> None:
        """初始化。config 为 VisionConfig（docs/06 §6.2 mineru/ollama/vision 配置项），M0 不校验。"""
        self.config = config

    def check_health(self) -> Any:
        """探测 MinerU/Ollama 可达性与模型存在性，返回 HealthStatus。"""
        raise NotImplementedError("M0 骨架：M2 实现")

    def understand(self, pdf_path: Path, question: str) -> Any:
        """MinerU 解析 PDF → 页面图片切片 → Ollama 推理 → Answer。"""
        raise NotImplementedError("M0 骨架：M2 实现")

    def extract_annotations(self, pdf_path: Path) -> list[Any]:
        """标注文字 OCR（双源之一）→ list[TextSpan]。"""
        raise NotImplementedError("M0 骨架：M2 实现")

    def _call_mineru(self, pdf_path: Path) -> Any:
        """内部：POST {mineru.endpoint}/file_parse 上传 PDF，返回解析结果。"""
        raise NotImplementedError("M0 骨架：M2 实现")

    def _call_ollama(self, images: list[Path], prompt: str) -> str:
        """内部：POST {ollama.endpoint}/api/generate，返回模型回复文本。"""
        raise NotImplementedError("M0 骨架：M2 实现")
