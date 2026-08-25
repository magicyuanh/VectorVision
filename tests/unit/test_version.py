"""冒烟测试：包可导入、CLI 入口存在、版本四路（V4 守护断言，docs/04 §6.1）。

运行前提：已在 venv 中 `pip install -e ".[dev]"`（否则 V3 dist-info 一项会跳过）。
"""

from __future__ import annotations

import re
from importlib import metadata
from pathlib import Path

import vv
from vv.cli import main

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PYPROJECT = PROJECT_ROOT / "pyproject.toml"
VERSION_PY = PROJECT_ROOT / "src" / "vv" / "version.py"


def _pyproject_version() -> str:
    text = PYPROJECT.read_text(encoding="utf-8")
    match = re.search(r"^version\s*=\s*[\"']([^\"']+)[\"']", text, flags=re.MULTILINE)
    assert match, "pyproject.toml 缺少 version"
    return match.group(1)


def _version_py_version() -> str:
    text = VERSION_PY.read_text(encoding="utf-8")
    match = re.search(r'__version__\s*=\s*["\']([^"\']+)["\']', text)
    assert match, "version.py 缺少 __version__"
    return match.group(1)


def test_package_importable() -> None:
    """包可导入且暴露 __version__。"""
    assert vv.__version__ == "0.3.0"


def test_cli_entry_exists() -> None:
    """CLI 入口存在且注册了 P0 命令。"""
    assert callable(main)
    commands = {cmd.name for cmd in main.commands.values()}
    assert {"version", "self-check", "analyze"} <= commands


def test_version_py_matches_pyproject() -> None:
    """V1 == V2：version.py 与 pyproject 一致。"""
    assert _version_py_version() == _pyproject_version()


def test_dist_info_matches_version_py() -> None:
    """V3 == V2：已安装 dist-info 与 version.py 一致（未安装时跳过）。"""
    try:
        installed = metadata.version("vv")
    except metadata.PackageNotFoundError:
        return  # 未安装环境跳过 V3 校验（README 有说明）
    assert installed == _version_py_version()
