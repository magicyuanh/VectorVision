"""包版本号（V2：版本四路之一）。

纪律（docs/04 §6.1）：本文件必须与 pyproject.toml `[project] version` 一致。
改版本流程：只改 pyproject.toml（唯一主源）→ 同步本文件 → 重装/重建 dist-info → 跑守护断言。
"""

__version__ = "0.3.0"
