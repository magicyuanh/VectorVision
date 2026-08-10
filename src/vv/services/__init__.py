"""vv.services：Service 层（业务编排，docs/05 §1.2）。

职责：转换→提取→融合→缓存；降级决策。
禁止：出现 HTTP、子进程、DXF 实体细节（铁律）。
M0 阶段仅目录占位（各 Service 类签名见 06 §4）；自 M1/M2/M3 起实现各 Service。
"""

from vv.services.fusion_service import FusionService
from vv.services.job_manager import JobManager
from vv.services.vector_service import VectorService
from vv.services.vision_service import VisionService

__all__ = ["VisionService", "VectorService", "FusionService", "JobManager"]
