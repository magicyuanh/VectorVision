"""全局常量（docs/09 §2.5 D-A7 / docs/11 §1.6 D-M19）。

SCHEMA_VERSION 与包版本解耦（docs/05 §4.1/§9）：
包版本走版本四路（pyproject 主源）；输出 JSON 顶层 `schemaVersion` 走本常量。
M3（D-M19）：SCHEMA_VERSION 1.0.0 → 2.0.0——DrawingReport 顶层首次落地
（新增 manifest/degraded/drawingType 字段 + 单路输出形态变更 = breaking，
semver major 表达；与包版本 0.3.0 解耦）。
P1（Q4A/D-P6）：SCHEMA_VERSION 2.0.0 → 2.1.0——additive minor 升版
（CrossCheckSummary +coverage、Confidence +verdict 两个新字段，见 docs/13）；
与包版本 0.5.0 解耦；后续 additive → minor、breaking → major。
"""

from __future__ import annotations

# 输出 JSON 顶层 schemaVersion（docs/05 §4.1 / docs/09 §5 第 3 条 / docs/11 D-M19 / docs/13 Q4A）。
SCHEMA_VERSION = "2.1.0"
