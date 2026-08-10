"""vv.fusion：融合层命名空间（薄封装，不重复实现）。

规范位置为 services/fusion_service.py（docs/04 §4.1、docs/05 §2.1、docs/06 §4.3）；
本包仅做再导出，保证 `vv.fusion.FusionService` 与 `vv.services.fusion_service.FusionService`
指向同一实现（无重复代码）。
"""

from vv.services.fusion_service import FusionService

__all__ = ["FusionService"]
