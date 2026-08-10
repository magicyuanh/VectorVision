"""全局常量（docs/09 §2.5 D-A7）。

SCHEMA_VERSION 与包版本 `0.1.0` 解耦（docs/05 §4.1/§9）：
包版本走版本四路（pyproject 主源）；输出 JSON 顶层 `schemaVersion` 走本常量。
"""

from __future__ import annotations

# 输出 JSON 顶层 schemaVersion（docs/05 §4.1 / docs/09 §5 第 3 条）。
SCHEMA_VERSION = "1.0.0"
