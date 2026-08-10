"""ODA 转换桥 Adapter（M1 实现，docs/06 §3.1 / docs/09 §2.2）。

封装 ODAFileConverter.exe 子进程：DWG→DXF(ACAD2018)（M1 主路径）+ DXF→DWG（往返冒烟）。
输入/输出均为目录（ODA 参数约定，docs/05 §2.2）；单文件失败不抛异常，收集到 self.errors。

**P0 关键约束（docs/09 §2.2 R1，QA 实测证据）**：ODAFileConverter.exe 是 GUI 异步程序——
转换完成返回主事件循环，**不主动退出进程**。因此 `_run_subprocess` **永不依赖
returncode 判定成功**；成功判定一律以「产物出现 + 文件名集合齐全」为准。
`timeout_sec` 语义 = 轮询窗口上限，不是 subprocess timeout。

**P0 能力边界（docs/09 §2.2 R10，实测 + 官方确认）**：ODA File Converter **不支持 PDF 输出**
（官方输出仅 DWG/DXF/DGN/DXB）。**M1 `fmt` 白名单 = {DXF}**；`fmt="pdf"` 直接抛
ConversionError（message 含「vv 当前不支持 PDF 输出」），**不传参 ODA**。M2 视觉路 PDF
由渲染路线（ezdxf drawing add-on 备选）负责。
"""

from __future__ import annotations

import re
import subprocess
import time
from contextlib import suppress
from pathlib import Path

from vv.config import OdaConfig
from vv.exceptions import ConversionError, OdaNotInstalledError

# 输出格式 → (输入扩展名, 产物扩展名)（fmt 小写归一化后使用）。
# - dxf：DWG 输入 → DXF 产物（M1 主路径，docs/09 §2.2）
# - dwg：DXF 输入 → DWG 产物（往返冒烟第一段 DXF→DWG，docs/09 §2.6 用例 1）
# - **无 PDF 分支（v1.3 R10）**：ODA 不支持 PDF；fmt="pdf" 在 convert() 入口直接抛错。
_FMT_SPEC: dict[str, tuple[str, str]] = {
    "dxf": ("dwg", "dxf"),
    "dwg": ("dxf", "dwg"),
}
# 轮询间隔（秒）。
_POLL_INTERVAL = 0.5


class OdaConverterAdapter:
    """DWG→DXF 目录级子进程转换器（外部资产：ODA File Converter；M1 白名单 {DXF}）。"""

    def __init__(self, config: OdaConfig | None = None) -> None:
        """初始化。config 为 OdaConfig（docs/06 §6.2 oda.* 配置项）。"""
        self.config = config if config is not None else OdaConfig()
        self.errors: list[dict[str, str]] = []

    def is_available(self) -> bool:
        """检测 ODAFileConverter.exe 是否存在。不抛异常；缺失时返回 False。"""
        return Path(self.config.exe_path).is_file()

    def get_version(self) -> str:
        """读取 ODA 版本字符串。缺失时抛 OdaNotInstalledError（docs/06 §3.4）。

        优先解析 exe 所在目录名（`ODAFileConverter 27.1.0` → `27.1.0`，Q4）；
        win32api 文件版本 API 可用时读 FileVersionInfo；均不可用返回目录名原文。
        """
        if not self.is_available():
            raise OdaNotInstalledError()
        exe = Path(self.config.exe_path)
        # ① 目录名解析：ODAFileConverter 27.1.0 / ODAFileConverter-27.1.0
        match = re.search(r"(\d+\.\d+(?:\.\d+)?)", exe.parent.name)
        if match:
            return match.group(1)
        # ② win32api 文件版本（仅 Windows 且模块可用时）
        try:
            import win32api  # type: ignore[import-untyped]  # noqa: PLC0415

            info = win32api.GetFileVersionInfo(str(exe), "\\")
            return str(info.get("FileVersion", exe.parent.name))
        except ImportError:
            pass
        except Exception:  # 版本读取失败不致命，降级目录名
            pass
        # ③ 兜底：目录名原文
        return exe.parent.name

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

        fmt: "dxf"（DWG 输入，M1 唯一白名单）；"dwg"（DXF 输入，往返冒烟）。
        version 仅 fmt="dxf" 生效。
        **fmt 白名单（v1.3 R10）**：`fmt="pdf"` 直接抛 ConversionError（message 含
        「vv 当前不支持 PDF 输出」），**不传参 ODA**——ODA 官方输出仅 DWG/DXF/DGN/DXB。
        单文件失败记录到 self.errors；整批失败抛 ConversionError。
        """
        self.errors = []
        fmt_key = fmt.lower()
        if fmt_key == "pdf":
            raise ConversionError(
                "vv 当前不支持 PDF 输出，视觉路 PDF 由 M2 渲染路线处理（ODA File Converter "
                "官方输出仅 DWG/DXF/DGN/DXB；docs/09 v1.3 R10）"
            )
        if fmt_key not in _FMT_SPEC:
            raise ConversionError(f"不支持的输出格式：{fmt!r}（支持 dxf/dwg）")

        if not self.is_available():
            raise OdaNotInstalledError()

        input_dir = Path(input_dir)
        output_dir = Path(output_dir)
        if not input_dir.is_dir():
            raise ConversionError(f"输入目录不存在：{input_dir}")

        # 期望产物集合 = 转换前枚举可转输入文件 stem + 对应扩展名（docs/09 §2.2）。
        in_ext, ext = _FMT_SPEC[fmt_key]
        inputs = sorted(p for p in input_dir.iterdir() if p.suffix.lower() == f".{in_ext}")
        if not inputs:
            raise ConversionError(f"输入目录无任何可转文件（*.{in_ext}）：{input_dir}")

        expected = {p.stem for p in inputs}

        # 目录前置：output_dir 不存在则创建；转换前清空（ODA 对已存在同名文件可能覆盖不完整）。
        output_dir.mkdir(parents=True, exist_ok=True)
        for old in output_dir.iterdir():
            if old.is_file():
                old.unlink()

        cmd = [
            self.config.exe_path,
            str(input_dir),
            str(output_dir),
            version,
            fmt_key.upper(),
            str(recurse),
            str(audit),
        ]
        self._run_subprocess(cmd, expected=expected, ext=ext, in_ext=in_ext)

        # 整批失败判定：窗口耗尽仍缺产物 → ConversionError（含缺失清单）。
        produced = {p.stem for p in output_dir.glob(f"*.{ext}")}
        missing = sorted(expected - produced)
        if missing:
            missing_desc = ", ".join(f"{name}.{ext}" for name in missing)
            raise ConversionError(
                f"ODA 转换失败：窗口 {self.config.timeout_sec}s 内未生成产物（{missing_desc}）；"
                "已产出：" + ", ".join(sorted(f"{s}.{ext}" for s in produced)) or "（无）",
                errors=list(self.errors),
            )

        return sorted(p for p in output_dir.glob(f"*.{ext}"))

    def _run_subprocess(
        self,
        cmd: list[str],
        *,
        expected: set[str],
        ext: str,
        in_ext: str,
    ) -> None:
        """产物轮询式子进程封装（P0 核心，docs/09 §2.2）。

        ① Popen 启动【不等待】；② 轮询 output_dir 产物集合是否与期望集合一致
        （间隔 0.5s，窗口 config.timeout_sec）；③ **永不依赖 returncode 判定成功**
        （GUI 不退出，proc.poll() 非 0 只作附加信息）；④ 收尾 proc.kill() + taskkill /T /F
        清进程树；⑤ 缺文件进 self.errors（单文件失败不抛）。
        """
        output_dir = Path(cmd[2])
        started_at = time.monotonic()
        deadline = started_at + self.config.timeout_sec
        # 显式 encoding="utf-8", errors="replace"（R4）；stderr 不捕获（GUI 正常不写 stdout）。
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            encoding="utf-8",
            errors="replace",
        )
        try:
            produced: set[str] = set()
            early_fail: int | None = None
            while True:
                produced = {p.stem for p in output_dir.glob(f"*.{ext}")}
                if expected <= produced:
                    return  # 产物集合齐全 → 成功（不依赖 returncode）
                # 附加信号：窗口内退出码非 0 → 提前判失败并记录退出码（辅助，非判定主依据）。
                retcode = proc.poll()
                if retcode is not None and retcode != 0:
                    early_fail = retcode
                    break
                if time.monotonic() >= deadline:
                    break
                time.sleep(_POLL_INTERVAL)

            # 窗口结束：期望集合 vs 实际产物集合求差集 → 每个缺失文件进 self.errors（不抛）。
            for name in sorted(expected - produced):
                self.errors.append(
                    {
                        "input": f"{name}.{in_ext}",
                        "error": f"产物缺失（窗口 {self.config.timeout_sec}s 内未生成 {ext}）",
                    }
                )
            if early_fail is not None:
                self.errors.append({"input": "<batch>", "error": f"进程提前退出，退出码 {early_fail}"})
        finally:
            self._terminate(proc)

    def _terminate(self, proc: subprocess.Popen[str]) -> None:
        """收尾清理：proc.kill() 终止主进程 + taskkill /T /F 杀进程树（ODA GUI 残留占文件锁）。"""
        with suppress(OSError):
            if proc.poll() is None:
                proc.kill()
        with suppress(OSError):
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
