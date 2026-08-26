"""UT-CONFIG / 异常层次测试（docs/09 T05 / R7）。

断言点：异常 hierarchy + exit_code 映射 + ServiceConfig 默认值 expandvars 展开 + OdaConfig 默认值。
"""

from __future__ import annotations

import os

from vv.config import (
    DEFAULT_ODA_EXE,
    DEFAULT_TMP_DIR,
    CrossCheckConfig,
    FusionConfig,
    OdaConfig,
    ServiceConfig,
)
from vv.constants import SCHEMA_VERSION
from vv.exceptions import (
    CadReadError,
    ConversionError,
    DependencyError,
    ExtractionError,
    OdaNotInstalledError,
)


def test_exception_hierarchy() -> None:
    """issubclass 全链正确（R7 UT-CONFIG）。"""
    assert issubclass(CadReadError, Exception)
    assert issubclass(DependencyError, CadReadError)
    assert issubclass(OdaNotInstalledError, DependencyError)
    assert issubclass(ConversionError, CadReadError)
    assert issubclass(ExtractionError, CadReadError)


def test_exception_exit_codes() -> None:
    """子类 exit_code 覆盖生效（R7 UT-CONFIG）。"""
    assert CadReadError("x").exit_code == 1
    assert DependencyError("x").exit_code == 2
    assert OdaNotInstalledError().exit_code == 2
    assert ConversionError("x").exit_code == 1
    assert ExtractionError("x").exit_code == 1


def test_oda_not_installed_message_has_install_hint() -> None:
    """OdaNotInstalledError message 含 install_oda.ps1 指引。"""
    assert "install_oda.ps1" in OdaNotInstalledError().args[0]


def test_conversion_error_carries_errors_list() -> None:
    """ConversionError 含 errors: list[dict] 属性。"""
    errs = [{"input": "a.dwg", "error": "产物缺失"}]
    exc = ConversionError("转换失败", errors=errs)
    assert exc.errors == errs


def test_schema_version_decoupled() -> None:
    """SCHEMA_VERSION 与包版本解耦（UT-VER-03；M3 升 2.0.0，P1 Q4A 升 2.1.0，docs/13）。"""
    assert SCHEMA_VERSION == "2.1.0"


def test_oda_config_defaults() -> None:
    """OdaConfig 默认值（docs/09 §2.2 exe 路径解析）。"""
    cfg = OdaConfig()
    assert cfg.exe_path == DEFAULT_ODA_EXE
    assert cfg.exe_path == r"C:\Program Files\ODA\ODAFileConverter 27.1.0\ODAFileConverter.exe"
    assert cfg.dxf_version == "ACAD2018"
    assert cfg.audit == 1
    assert cfg.recurse == 0
    assert cfg.timeout_sec == 600


def test_service_config_expandvars() -> None:
    """ServiceConfig 默认值 expandvars 展开（R7 UT-CONFIG）。"""
    cfg = ServiceConfig()
    assert cfg.tmp_dir == DEFAULT_TMP_DIR
    expanded = cfg.expanded_tmp_dir()
    assert "%LOCALAPPDATA%" not in expanded
    # 在 Windows 上 LOCALAPPDATA 存在且被展开
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA", "")
        assert local and expanded == os.path.join(local, "VectorVision", "tmp")
    # 展开结果应为绝对路径（非含 %VAR% 的原文）
    assert not expanded.startswith("%")


def test_service_config_custom_tmp_dir() -> None:
    """自定义 tmp_dir 时 expandvars 同样展开。"""
    cfg = ServiceConfig(tmp_dir=r"%TEMP%\vv-tmp")
    expanded = cfg.expanded_tmp_dir()
    assert "%TEMP%" not in expanded
    assert expanded.endswith(("vv-tmp", "vv-tmp\\"))


def test_cross_check_config_defaults() -> None:
    """CrossCheckConfig 默认值（docs/11 §3.2 D-M25：abs_tolerance=0.01 替代 rel_tolerance=0.02）。"""
    cfg = CrossCheckConfig()
    assert cfg.enabled is True
    assert cfg.abs_tolerance == 0.01
    assert cfg.dimension_only is True


def test_fusion_config_defaults() -> None:
    """FusionConfig 默认值（含嵌套 CrossCheckConfig）。"""
    cfg = FusionConfig()
    assert cfg.cross_check.enabled is True
    assert cfg.cross_check.abs_tolerance == 0.01
    assert cfg.cross_check.dimension_only is True


def test_cross_check_config_custom() -> None:
    """CrossCheckConfig 可自定义容差（容差边界测试 UT-FS-14 依赖）。"""
    cfg = CrossCheckConfig(enabled=False, abs_tolerance=0.5, dimension_only=False)
    assert cfg.enabled is False
    assert cfg.abs_tolerance == 0.5
    assert cfg.dimension_only is False
    assert FusionConfig(cross_check=cfg).cross_check.abs_tolerance == 0.5
