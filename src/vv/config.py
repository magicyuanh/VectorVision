"""配置模型（M1 最小可用集，docs/06 §6.2 / docs/09 §2.5）。

M1 只落本期使用的键；TOML 文件加载 / `--config` / `config.toml` 示例 M3 补全（Q5）。
默认值纪律（docs/09 §5 第 13 条）：含 `%VAR%` 的默认路径在构造时经
`os.path.expandvars` 展开（`expanded_tmp_dir()`），供 UT-CONFIG 断言。
"""

from __future__ import annotations

import os

from pydantic import BaseModel

# ODA 默认安装路径（版本化目录，用户已装 27.1.0；docs/09 §2.2 exe 路径解析）。
DEFAULT_ODA_EXE = r"C:\Program Files\ODA\ODAFileConverter 27.1.0\ODAFileConverter.exe"
# 默认临时目录：%LOCALAPPDATA%\VectorVision\tmp（英文路径，规避中文路径子进程风险，R4）。
DEFAULT_TMP_DIR = r"%LOCALAPPDATA%\VectorVision\tmp"


class OdaConfig(BaseModel):
    """ODA 转换桥配置（docs/06 §6.2 oda.* 键，M1 子集）。"""

    exe_path: str = DEFAULT_ODA_EXE
    dxf_version: str = "ACAD2018"
    audit: int = 1
    recurse: int = 0
    # 轮询窗口上限（秒）——不是 subprocess timeout（docs/09 §2.2 超时语义）。
    timeout_sec: int = 600


class EzdxfConfig(BaseModel):
    """EzdxfAdapter 配置（M1 无配置项，占位；M3 可加提取阈值等）。"""

    pass


class ServiceConfig(BaseModel):
    """Service 层配置（docs/09 §2.5）。"""

    tmp_dir: str = DEFAULT_TMP_DIR
    tmp_keep: bool = False

    def expanded_tmp_dir(self) -> str:
        """返回展开 `%VAR%` 后的临时目录（默认值纪律，R7）。"""
        return os.path.expandvars(self.tmp_dir)
