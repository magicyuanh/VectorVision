#!/usr/bin/env python
"""版本四路守护断言（V4，docs/04 §6.1）。

校验四处版本一致：
  V1 pyproject.toml `[project] version`
  V2 src/vv/version.py `__version__`
  V3 已安装 dist-info（importlib.metadata）
  V4 本脚本（守护断言本体，与 V1 一致即通过）

用法：python scripts/check_version.py
退出码：0=一致；1=不一致（打印每处实际值）。
"""

from __future__ import annotations

import re
import sys
from importlib import metadata
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = PROJECT_ROOT / "pyproject.toml"
VERSION_PY = PROJECT_ROOT / "src" / "vv" / "version.py"
DIST_NAME = "vv"


def read_pyproject_version() -> str:
    """从 pyproject.toml 读取 [project] version（唯一主源 V1）。"""
    text = PYPROJECT.read_text(encoding="utf-8")
    match = re.search(r"^version\s*=\s*[\"']([^\"']+)[\"']", text, flags=re.MULTILINE)
    if not match:
        raise SystemExit(f"[error] 无法从 {PYPROJECT} 解析 version")
    return match.group(1)


def read_version_py() -> str:
    """从 src/vv/version.py 读取 __version__（V2）。"""
    text = VERSION_PY.read_text(encoding="utf-8")
    match = re.search(r'__version__\s*=\s*["\']([^"\']+)["\']', text)
    if not match:
        raise SystemExit(f"[error] 无法从 {VERSION_PY} 解析 __version__")
    return match.group(1)


def read_dist_info_version() -> str:
    """读取已安装 dist-info METADATA 版本（V3）。未安装时返回 None。"""
    try:
        return metadata.version(DIST_NAME)
    except metadata.PackageNotFoundError:
        return None


def main() -> int:
    v1 = read_pyproject_version()
    v2 = read_version_py()
    v3 = read_dist_info_version()

    sources: dict[str, str | None] = {
        "V1 pyproject.toml": v1,
        "V2 src/vv/version.py": v2,
        "V3 dist-info (importlib.metadata)": v3,
    }

    ok = True
    for name, value in sources.items():
        status = "ok" if value == v1 else "MISMATCH"
        if value != v1:
            ok = False
        print(f"[{status}] {name} = {value}")

    if not ok:
        print(
            "[error] 版本四路不一致！请只修改 pyproject.toml（唯一主源），"
            "然后同步 version.py、重装 dist-info（pip install -e .），再重跑本脚本。"
        )
        return 1

    print(f"[ok] 版本四路一致：{v1}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
