"""通用模型：FileMeta / DegradationInfo（docs/05 §4.1.1/4.5，M1 实现）。

pydantic v2；JSON 输出统一 camelCase（docs/05 §4.6 / docs/09 §2.1）：
`absolute_path`→`absolutePath`、`size_bytes`→`sizeBytes`、`fallback_mode`→`fallbackMode`。
M3 起融合模型（Confidence / CrossCheckItem / FusionResult / Manifest / Artifact）
归 `models/fusion.py`（docs/11 §3.1 / §7 第 9 条），本模块不再占位。
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class CamelModel(BaseModel):
    """基类：snake_case 字段 + camelCase JSON 别名（populate_by_name 允许两种命名构造）。"""

    model_config = ConfigDict(populate_by_name=True, alias_generator=to_camel)


class FileMeta(CamelModel):
    """源文件元信息（docs/05 §4.1.1）。"""

    file: str  # 相对输出 JSON 所在目录
    absolute_path: str | None = None  # 仅 include_absolute_path=true 时输出
    mtime: str  # ISO 8601 UTC
    size_bytes: int
    sha256: str | None = None


class DegradationInfo(CamelModel):
    """降级标记（docs/05 §4.5 / docs/09 §2.1）。"""

    degraded: bool = False
    reason: str | None = None  # dxf_convert_failed / dxf_empty / dxf_recovered / ...
    detail: str | None = None
    fallback_mode: str | None = None  # vector_only / vision_only


__all__ = ["CamelModel", "FileMeta", "DegradationInfo"]
