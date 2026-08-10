"""异常层次（docs/06 §3.4，M1 实现基类 + 本期用到的子类）。

层次与 exit_code 映射（docs/09 §2.5 表 + M2 扩充 D-M8）：

| 异常 | 继承 | exit_code |
|---|---|---|
| CadReadError | Exception | 1 |
| DependencyError | CadReadError | 2 |
| OdaNotInstalledError | DependencyError | 2 |
| VisionUnavailableError | DependencyError | 2 |
| ConversionError | CadReadError | 1（含 errors: list[dict]） |
| ExtractionError | CadReadError | 1 |

纪律（docs/09 §5 第 8 条 + docs/10 §7 第 5 条）：Adapter 只抛本层异常；
Service 捕获转降级标记；未知异常顶层 CLI 捕获退出码 1。
"""

from __future__ import annotations


class CadReadError(Exception):
    """vv 工具族异常基类。message + exit_code（CLI 机器可读，docs/06 §2.4）。"""

    exit_code: int = 1

    def __init__(self, message: str, *, exit_code: int | None = None) -> None:
        """初始化。exit_code 可选覆盖类级默认。"""
        super().__init__(message)
        if exit_code is not None:
            self.exit_code = exit_code


class DependencyError(CadReadError):
    """外部依赖缺失/不可用（ODA 等）。"""

    exit_code: int = 2


class OdaNotInstalledError(DependencyError):
    """ODAFileConverter 未安装/不可执行。message 含安装指引（docs/09 §2.2）。"""

    exit_code: int = 2

    def __init__(self, message: str | None = None, *, exit_code: int | None = None) -> None:
        """初始化；默认 message 指向 install_oda.ps1。"""
        if message is None:
            message = (
                "未检测到 ODAFileConverter。请运行 scripts\\install_oda.ps1 安装"
                "（或检查 oda.exe_path 配置）。"
            )
        super().__init__(message, exit_code=exit_code)


class VisionUnavailableError(DependencyError):
    """MinerU/Ollama 不可用/超时/模型缺失（docs/06 §3.4 / docs/10 §3.3 D-M8）。

    message 含服务地址与启动指引（MinerU nssm / ollama pull 提示）。
    """

    exit_code: int = 2

    def __init__(self, message: str | None = None, *, exit_code: int | None = None) -> None:
        """初始化；默认 message 指向两类服务的启动指引。"""
        if message is None:
            message = (
                "MinerU/Ollama 视觉服务不可用。请确认：MinerU 服务已启动"
                "（nssm MinerUService，http://127.0.0.1:8000/health）；"
                "Ollama 已启动且模型已拉取（ollama pull qwen3-vl:30b）。"
            )
        super().__init__(message, exit_code=exit_code)


class ConversionError(CadReadError):
    """ODA 转换整批失败（exe 缺失/无可转文件/窗口耗尽零产物/提前退出）。"""

    exit_code: int = 1

    def __init__(
        self,
        message: str,
        *,
        errors: list[dict[str, str]] | None = None,
        exit_code: int | None = None,
    ) -> None:
        """初始化；errors 为文件级错误列表 `[{"input": ..., "error": ...}]`。"""
        super().__init__(message, exit_code=exit_code)
        self.errors: list[dict[str, str]] = errors or []


class ExtractionError(CadReadError):
    """DXF 加载/提取失败。message 含路径与原因（F2-3 报错清晰）。"""

    exit_code: int = 1


class RenderError(CadReadError):
    """渲染失败：空图/损坏/产物缺失/matplotlib 不可用（docs/10 §1.1，M2 新增）。

    Service 层捕获转降级标记（reason=render_failed），不跨 CLI 传播（非致命）。
    """

    exit_code: int = 1
