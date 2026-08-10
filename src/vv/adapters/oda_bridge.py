"""ODA 转换桥 Adapter（M0 骨架：仅接口签名，无业务逻辑）。

契约见 docs/06 §3.1；类图见 docs/05 §3。
封装 ODAFileConverter.exe 子进程：DWG→PDF / DWG→DXF(ACAD2018)。
输入/输出均为目录（ODA 参数约定，docs/05 §2.2）；单文件失败不抛异常，收集到 self.errors。
M1 实现 convert() 与 _run_subprocess()；M0 仅 is_available()/get_version() 可先行落地。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


class OdaConverterAdapter:
    """DWG→PDF/DXF 目录级子进程转换器（外部资产：ODA File Converter）。"""

    def __init__(self, config: Any) -> None:
        """初始化。config 为 OdaConfig（docs/06 §6.2 oda.* 配置项），M0 不校验。"""
        self.config = config
        self.errors: list[dict[str, str]] = []

    def is_available(self) -> bool:
        """检测 ODAFileConverter.exe 是否存在。不抛异常；缺失时返回 False。"""
        raise NotImplementedError("M0 骨架：M1 实现")

    def get_version(self) -> str:
        """读取 ODA 版本字符串。缺失时抛 OdaNotInstalledError（docs/06 §3.4）。"""
        raise NotImplementedError("M0 骨架：M1 实现")

    def convert(
        self,
        input_dir: Path,
        output_dir: Path,
        fmt: str,
        version: str = "ACAD2018",
        recurse: int = 0,
        audit: int = 1,
    ) -> list[Path]:
        """目录级转换，返回产物路径列表（按文件排序）。

        fmt: "pdf" | "dxf"；version 仅 fmt="dxf" 生效。
        单文件失败记录到 self.errors；整批失败抛 ConversionError。
        """
        raise NotImplementedError("M0 骨架：M1 实现")

    def _run_subprocess(self, cmd: list[str]) -> None:
        """内部：subprocess.run 封装，显式 encoding="utf-8"，超时=oda.timeout_sec。"""
        raise NotImplementedError("M0 骨架：M1 实现")
