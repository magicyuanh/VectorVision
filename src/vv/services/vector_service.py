"""VectorService：矢量路编排（M1 实现，docs/06 §4.2 / docs/09 §2.4）。

analyze() 编排：确保 DXF → EzdxfAdapter 五提取器 → VectorReport；
单路失败转降级标记，不抛异常（docs/09 §2.4 约定）。
"""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from typing import Any

from vv.config import ServiceConfig
from vv.exceptions import ConversionError, ExtractionError, OdaNotInstalledError
from vv.models.report import VectorReport


class VectorService:
    """精确提取编排（路径 B）。"""

    def __init__(self, oda: Any, ezdxf: Any, config: ServiceConfig | None = None) -> None:
        """oda: OdaConverterAdapter；ezdxf: EzdxfAdapter；config: ServiceConfig。"""
        self.oda = oda
        self.ezdxf = ezdxf
        self.config = config if config is not None else ServiceConfig()

    def analyze(self, dwg_path: Path, *, dxf_path: Path | None = None) -> VectorReport:
        """矢量路编排 → VectorReport（不抛异常；单路失败转降级标记，docs/09 §2.4）。

        1. dxf 路径确定：dxf_path 显式 → 直通；否则 ODA 转换到英文临时目录
           tmp/run-<uuid>/（R4）。
        2. 转换失败 → _degrade("dxf_convert_failed")。
        3. load；recovered=True → 强制降级标记（dxf_recovered，R3）。
        4. 五提取器（顺序固定：layers/texts/dimensions/blocks/entity_stats）。
        5. 组装 VectorReport：recovered/empty 时置 degraded。
        """
        dwg_path = Path(dwg_path)

        if dxf_path is not None:
            # dxf_path 显式传入 → 直通（跳过 ODA）
            source_dxf: Path = Path(dxf_path)
            tmp_dir: Path | None = None
            cleanup_tmp = False
        else:
            # ODA 转换到英文临时目录 tmp/run-<uuid>/
            if not self.oda.is_available():
                raise OdaNotInstalledError()  # 致命：无 dxf 来源且 ODA 不可用（docs/09 §2.4）
            tmp_dir = self._make_tmp_dir()
            cleanup_tmp = not self.config.tmp_keep
            try:
                converted = self._convert_to_dxf(dwg_path, tmp_dir)
            except ConversionError as exc:
                return self._degrade("dxf_convert_failed", detail=self._detail_from(exc))
            except Exception as exc:  # 未知转换异常同样转降级
                return self._degrade("dxf_convert_failed", detail=str(exc))
            if converted is None:
                return self._degrade(
                    "dxf_convert_failed",
                    detail="ODA 转换未产出 DXF 产物",
                )
            source_dxf = converted

        try:
            doc, recovered = self.ezdxf.load(source_dxf)
        except ExtractionError as exc:
            return self._degrade("dxf_convert_failed", detail=self._detail_from(exc))
        finally:
            if cleanup_tmp and tmp_dir is not None:
                shutil.rmtree(tmp_dir, ignore_errors=True)

        # 五提取器（顺序固定，docs/09 §2.4）
        report = VectorReport(
            layers=self.ezdxf.extract_layers(doc),
            texts=self.ezdxf.extract_texts(doc),
            dimensions=self.ezdxf.extract_dimensions(doc),
            blocks=self.ezdxf.extract_blocks(doc),
            entity_stats=self.ezdxf.extract_entity_stats(doc),
        )

        # 降级判定（R3/R6）
        if recovered:
            report.degraded.degraded = True
            report.degraded.reason = "dxf_recovered"
            report.degraded.detail = "DXF 损坏，已用 ezdxf.recover 兜底加载"
        elif report.entity_stats.is_empty:
            report.degraded.degraded = True
            report.degraded.reason = "dxf_empty"
            report.degraded.detail = "DXF 的 modelspace 无任何实体"
        return report

    def _degrade(self, reason: str, *, detail: str | None = None) -> VectorReport:
        """构造降级 VectorReport（docs/05 §4.5 DegradationInfo）。"""
        report = VectorReport()
        report.degraded.degraded = True
        report.degraded.reason = reason
        report.degraded.detail = detail
        return report

    def _make_tmp_dir(self) -> Path:
        """创建英文临时目录 tmp/run-<uuid>/（R4：规避中文路径子进程风险）。"""
        base = Path(self.config.expanded_tmp_dir())
        run_dir = base / f"run-{uuid.uuid4().hex}"
        run_dir.mkdir(parents=True, exist_ok=True)
        return run_dir

    def _convert_to_dxf(self, dwg_path: Path, tmp_dir: Path) -> Path | None:
        """单文件 DWG → 临时目录 → ODA 转 DXF；返回产物路径（无产物返回 None）。"""
        input_dir = tmp_dir / "input"
        output_dir = tmp_dir / "output"
        input_dir.mkdir(parents=True, exist_ok=True)
        # M1 简版：复制 dwg 到 tmp 单文件目录（M3 JobManager 完善，docs/09 §2.4）。
        shutil.copy2(dwg_path, input_dir / dwg_path.name)
        products = self.oda.convert(
            input_dir=input_dir,
            output_dir=output_dir,
            fmt="dxf",
            version=self._oda_dxf_version(),
            audit=1,
        )
        if not products:
            return None
        return Path(products[0])

    def _oda_dxf_version(self) -> str:
        """读取 ODA 目标 DXF 版本（优先 oda.config.dxf_version，默认 ACAD2018）。"""
        oda_config = getattr(self.oda, "config", None)
        version = getattr(oda_config, "dxf_version", None)
        return str(version) if version else "ACAD2018"

    @staticmethod
    def _detail_from(exc: Exception) -> str:
        """把异常转成摘要字符串（降级 detail 用）。"""
        errors = getattr(exc, "errors", None)
        if isinstance(errors, list) and errors:
            return str(errors)[:500]
        return str(exc)
