"""路径 A 视觉子模型（docs/05 §4.2 / docs/10 §3.1，M2 实现）。

pydantic v2 + `CamelModel`（snake_case 字段 / camelCase JSON alias，05 §4.6）：
`title_block`→`titleBlock`、`latency_ms`→`latencyMs`、`page_count`→`pageCount`。
供 M3 融合：`TextSpan.source="vision_ocr"`（与 vector.dimensions 交叉校验）、
`Answer` 语义摘要（DrawingReport）。
"""

from __future__ import annotations

from typing import Any

from vv.models.common import CamelModel


class BBox(CamelModel):
    """页面坐标包围盒（相对页面，MinerU 有则填）。"""

    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0


class TextSpan(CamelModel):
    """OCR 文本段（MinerU 产出；供融合区分来源，source=vision_ocr）。"""

    text: str  # OCR 文本（中文完整）
    page: int = 1  # 页码（1-based；渲染单页恒 1）
    bbox: BBox | None = None  # 页面坐标包围盒（MinerU 有则填）
    confidence: float | None = None  # 0~1（MinerU OCR 置信度；拿不到为 null，O8）
    source: str = "vision_ocr"  # 供融合区分来源（06 §4.2 / 05 §4.2）


class Answer(CamelModel):
    """qwen3-vl 图像级语义回答（docs/10 §1.3 / §3.1）。"""

    # question/text 给空串默认：供 VisionReport.answer = Field(default_factory=Answer)
    # 零参构造（mypy strict 要求）；实际值由 Service 填充。
    question: str = ""  # 实际提问（默认模板，见 OllamaConfig.prompt_template）
    text: str = ""  # 模型回答全文
    title_block: dict[str, str] = {}  # 标题栏关键项（尽力而为 JSON，抽不到为空 dict）
    model: str = "qwen3-vl:30b"  # 模型标识（读 ollama.model 配置）
    latency_ms: int = 0  # 推理耗时（毫秒）


class ParseResult(CamelModel):
    """MinerU /parse 响应规整（Adapter 内部契约，不跨 Service）。

    实测 /parse 响应：`{status, output_dir, md_path, files, markdown}`（docs/10 §1.2
    预期 md_content/blocks 与实测有出入，M2 按实测归一：markdown 存全文，
    blocks 从 `files` 中 `*_content_list.json` 读取的结构化块列表）。
    """

    md_content: str = ""  # markdown 全文（MinerU 响应的 markdown 字段）
    blocks: list[dict[str, Any]] = []  # 结构化块列表（text/table/image 等，content_list）
    page_count: int = 1
    raw: dict[str, Any] = {}  # 原始 JSON 兜底（调试/审计）
    ok: bool = True
    error: str | None = None


class HealthStatus(CamelModel):
    """探测结果（docs/05 §3.3 dataclass 语义，用 pydantic 对齐项目风格）。"""

    ok: bool = False
    mineru_ok: bool = False
    ollama_ok: bool = False
    model_ok: bool = False  # qwen3-vl:30b 是否在 /api/tags
    detail: str | None = None  # 失败摘要（含端点地址）


__all__ = ["BBox", "TextSpan", "Answer", "ParseResult", "HealthStatus"]
