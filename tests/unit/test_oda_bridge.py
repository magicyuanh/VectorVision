"""转换桥 UT（T03 / docs/09 T05）。

断言：参数顺序、轮询完成判定（FakePopen 产物集合齐全→成功）、returncode 不依赖、
零产物窗口耗尽→ConversionError、缺文件→self.errors 不抛、单文件失败收集。
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from vv.adapters.oda_bridge import OdaConverterAdapter
from vv.config import OdaConfig
from vv.exceptions import ConversionError, OdaNotInstalledError


class FakePopen:
    """可控 subprocess.Popen 替身：记录 cmd；poll() 返回模拟退出码；kill 记录调用。

    类级 `produce` 回调在构造时被调用，用于模拟「ODA 立即生成产物」。
    """

    instances: list[FakePopen] = []
    produce: Callable[[FakePopen], None] | None = None

    def __init__(self, cmd: list[str], **kwargs: Any) -> None:
        self.cmd = cmd
        self.args = cmd  # subprocess.run 内部 CompletedProcess 需要
        self.kwargs = kwargs
        self.poll_count = 0
        self.killed = False
        self.pid = 12345
        FakePopen.instances.append(self)
        if FakePopen.produce is not None:
            FakePopen.produce(self)

    def __enter__(self) -> FakePopen:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def poll(self) -> int | None:
        self.poll_count += 1
        return self.retcode if self.retcode is not None else None

    def communicate(self, input: Any = None, timeout: float | None = None) -> tuple[bytes, bytes]:
        """兼容 subprocess.run 内部调用（_terminate 的 taskkill）。"""
        return b"", b""

    def kill(self) -> None:
        self.killed = True

    retcode: int | None = None


@pytest.fixture(autouse=True)
def _reset_fake(monkeypatch: pytest.MonkeyPatch) -> None:
    """每个用例重置 FakePopen 全局状态 + 替换 subprocess.Popen。"""
    FakePopen.instances = []
    FakePopen.produce = None
    FakePopen.retcode = None
    monkeypatch.setattr(subprocess, "Popen", FakePopen)


@pytest.fixture()
def bridge(tmp_path: Path) -> OdaConverterAdapter:
    """构造 OdaConverterAdapter：exe 指向假路径（is_available True），短窗口。"""
    cfg = OdaConfig(exe_path=str(tmp_path / "ODAFileConverter.exe"), timeout_sec=2)
    (tmp_path / "ODAFileConverter.exe").write_bytes(b"MZ")
    return OdaConverterAdapter(cfg)


def _make_input(tmp_path: Path, names: list[str]) -> Path:
    """创建输入目录并写入假 DWG 文件（非空，保证被枚举）。"""
    d = tmp_path / "in"
    d.mkdir(parents=True, exist_ok=True)
    for n in names:
        (d / n).write_bytes(b"AC1027" * 10)
    return d


def _make_output(tmp_path: Path) -> Path:
    out = tmp_path / "out"
    out.mkdir(parents=True, exist_ok=True)
    return out


def test_convert_parameter_order(bridge: OdaConverterAdapter, tmp_path: Path) -> None:
    """参数顺序固定 [input][output][version][fmt][recurse][audit]（R2）。"""
    in_dir = _make_input(tmp_path, ["a.dwg"])
    out_dir = _make_output(tmp_path)

    def produce(_p: FakePopen) -> None:
        (out_dir / "a.dxf").write_bytes(b"DXF")

    FakePopen.produce = produce
    products = bridge.convert(in_dir, out_dir, "dxf", version="ACAD2018", recurse=0, audit=1)
    # 找到真正的转换命令（过滤掉 _terminate 的 taskkill 调用）
    cmd = next(p.cmd for p in FakePopen.instances if p.cmd[0] == str(bridge.config.exe_path))
    assert cmd == [
        str(bridge.config.exe_path),
        str(in_dir),
        str(out_dir),
        "ACAD2018",
        "DXF",
        "0",
        "1",
    ]
    assert [p.name for p in products] == ["a.dxf"]


def test_convert_success_products_ready(bridge: OdaConverterAdapter, tmp_path: Path) -> None:
    """产物集合齐全 → 成功（returncode None 也成功，不依赖退出码）。"""
    in_dir = _make_input(tmp_path, ["a.dwg", "b.dwg"])
    out_dir = _make_output(tmp_path)

    def produce(_p: FakePopen) -> None:
        (out_dir / "a.dxf").write_bytes(b"DXF-A")
        (out_dir / "b.dxf").write_bytes(b"DXF-B")

    FakePopen.produce = produce
    products = bridge.convert(in_dir, out_dir, "dxf")
    assert sorted(p.name for p in products) == ["a.dxf", "b.dxf"]
    assert bridge.errors == []


def test_success_even_with_nonzero_returncode(bridge: OdaConverterAdapter, tmp_path: Path) -> None:
    """**永不依赖 returncode 判定成功**：退出码非 0 但产物齐全 → 仍成功（R1 核心）。"""
    in_dir = _make_input(tmp_path, ["a.dwg"])
    out_dir = _make_output(tmp_path)

    def produce(p: FakePopen) -> None:
        p.retcode = 1  # GUI 退出码非 0（模拟退出但产物已生成）
        (out_dir / "a.dxf").write_bytes(b"DXF")

    FakePopen.produce = produce
    products = bridge.convert(in_dir, out_dir, "dxf")
    assert [p.name for p in products] == ["a.dxf"]
    assert bridge.errors == []


def test_zero_products_window_expired_raises(bridge: OdaConverterAdapter, tmp_path: Path) -> None:
    """「零产物」只在窗口耗尽后判定 → 抛 ConversionError（含缺失清单）。"""
    in_dir = _make_input(tmp_path, ["a.dwg"])
    out_dir = _make_output(tmp_path)
    with pytest.raises(ConversionError) as excinfo:
        bridge.convert(in_dir, out_dir, "dxf")
    assert "未生成" in str(excinfo.value)
    assert excinfo.value.errors  # 文件级错误已收集
    assert any(e["input"] == "a.dwg" for e in excinfo.value.errors)


def test_missing_single_file_goes_to_errors(bridge: OdaConverterAdapter, tmp_path: Path) -> None:
    """缺文件进 self.errors（单文件失败不抛；整批仍失败抛 ConversionError 含缺失清单）。"""
    in_dir = _make_input(tmp_path, ["a.dwg", "b.dwg"])
    out_dir = _make_output(tmp_path)

    def produce(_p: FakePopen) -> None:
        (out_dir / "a.dxf").write_bytes(b"DXF-A")  # b.dxf 缺失

    FakePopen.produce = produce
    with pytest.raises(ConversionError) as excinfo:
        bridge.convert(in_dir, out_dir, "dxf")
    assert "b" in str(excinfo.value)
    assert any(e["input"] == "b.dwg" for e in excinfo.value.errors)


def test_process_killed_on_success(bridge: OdaConverterAdapter, tmp_path: Path) -> None:
    """收尾 proc.kill() 清进程树（GUI 不主动退出）。"""
    in_dir = _make_input(tmp_path, ["a.dwg"])
    out_dir = _make_output(tmp_path)

    def produce(_p: FakePopen) -> None:
        (out_dir / "a.dxf").write_bytes(b"DXF")

    FakePopen.produce = produce
    bridge.convert(in_dir, out_dir, "dxf")
    # 真正的转换进程被 kill（排除 taskkill 子进程）
    conv = next(p for p in FakePopen.instances if p.cmd[0] == str(bridge.config.exe_path))
    assert conv.killed is True


def test_is_available_missing_exe(tmp_path: Path) -> None:
    """exe 缺失 → is_available False；convert 抛 OdaNotInstalledError。"""
    cfg = OdaConfig(exe_path=str(tmp_path / "missing.exe"))
    b = OdaConverterAdapter(cfg)
    assert b.is_available() is False
    with pytest.raises(OdaNotInstalledError):
        b.convert(tmp_path, tmp_path / "out", "dxf")


def test_no_convertible_inputs(bridge: OdaConverterAdapter, tmp_path: Path) -> None:
    """输入目录无任何可转文件 → ConversionError。"""
    empty_dir = tmp_path / "empty_in"
    empty_dir.mkdir(parents=True, exist_ok=True)
    with pytest.raises(ConversionError) as excinfo:
        bridge.convert(empty_dir, tmp_path / "out", "dxf")
    assert "无任何可转文件" in str(excinfo.value)


def test_unsupported_fmt(bridge: OdaConverterAdapter, tmp_path: Path) -> None:
    """不支持格式 → ConversionError。"""
    with pytest.raises(ConversionError):
        bridge.convert(tmp_path, tmp_path / "out", "png")


def test_pdf_fmt_raises_with_whitelist_message(bridge: OdaConverterAdapter, tmp_path: Path) -> None:
    """fmt 白名单（v1.3 R10）：fmt="pdf" → 抛 ConversionError 且 message 含「vv 当前不支持 PDF 输出」。

    关键：不传参 ODA（FakePopen 不应被调用——PDF 分支在启动子进程前即抛）。
    """
    in_dir = _make_input(tmp_path, ["a.dwg"])
    with pytest.raises(ConversionError) as excinfo:
        bridge.convert(in_dir, tmp_path / "out", "pdf")
    assert "vv 当前不支持 PDF 输出" in str(excinfo.value)
    # 白名单校验在 exe 可用性检查之后、子进程启动之前：FakePopen 未被调用（不传参 ODA）
    assert FakePopen.instances == []


def test_get_version_from_dirname(tmp_path: Path) -> None:
    """get_version 从 exe 目录名解析（ODAFileConverter 27.1.0 → 27.1.0）。"""
    exe_dir = tmp_path / "ODAFileConverter 27.1.0"
    exe_dir.mkdir(parents=True)
    (exe_dir / "ODAFileConverter.exe").write_bytes(b"MZ")
    b = OdaConverterAdapter(OdaConfig(exe_path=str(exe_dir / "ODAFileConverter.exe")))
    assert b.get_version() == "27.1.0"


def test_get_version_missing_raises(tmp_path: Path) -> None:
    """exe 缺失 → get_version 抛 OdaNotInstalledError。"""
    b = OdaConverterAdapter(OdaConfig(exe_path=str(tmp_path / "none.exe")))
    with pytest.raises(OdaNotInstalledError):
        b.get_version()
