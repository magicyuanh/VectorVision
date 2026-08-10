"""冒烟测试：包导入与 CLI 骨架（M0 范围）。

真实业务逻辑（转换/提取/融合）不在此处验证——M1/M2/M3 各里程碑 gate 覆盖。
"""

from __future__ import annotations

import vv
from vv.adapters import dxf_adapter, oda_bridge, vision_adapter
from vv.fusion import FusionService
from vv.services import JobManager, VectorService, VisionService, vision_service  # noqa: F401


def test_package_import() -> None:
    """包顶层可导入。"""
    assert vv.__version__


def test_adapter_skeleton_exists() -> None:
    """Adapter 层骨架模块存在（只留缝）。"""
    assert hasattr(oda_bridge, "OdaConverterAdapter")
    assert hasattr(vision_adapter, "VisionAdapter")
    assert hasattr(dxf_adapter, "EzdxfAdapter")


def test_fusion_skeleton_exists() -> None:
    """融合层骨架存在。"""
    assert FusionService.__name__ == "FusionService"


def test_service_skeleton_exists() -> None:
    """Service 层骨架存在（含 JobManager 编排入口）。"""
    assert VisionService.__name__ == "VisionService"
    assert VectorService.__name__ == "VectorService"
    assert JobManager.__name__ == "JobManager"
