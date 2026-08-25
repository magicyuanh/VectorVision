"""配置模型（M1 最小可用集 + M2 视觉路配置，docs/06 §6.2 / docs/09 §2.5 / docs/10 §3.2）。

M1 只落本期使用的键；TOML 文件加载 / `--config` / `config.toml` 示例 M3 补全（Q5）。
M2 新增（D-M7）：RenderConfig / MinerUConfig / OllamaConfig / VisionConfig 四类，
对齐 06 §6.2 mineru.*/ollama.*/vision.* 键 + M2 渲染键（dpi/字体/backend）。
默认值纪律（docs/09 §5 第 13 条）：含 `%VAR%` 的默认路径在构造时经
`os.path.expandvars` 展开（`expanded_tmp_dir()`），供 UT-CONFIG 断言。
"""

from __future__ import annotations

import os

from pydantic import BaseModel, Field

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


class RenderConfig(BaseModel):
    """渲染管线配置（docs/10 §3.2 D-M7，M2 新增）。"""

    # 渲染后端：ezdxf_matplotlib（M2 唯一实现）；trueview 预留（05「Adapter 只留缝」）。
    backend: str = "ezdxf_matplotlib"
    # PNG 渲染 DPI（显存/质量平衡，06 §6.2 vision.pdf_page_dpi 对齐）。
    dpi: int = 150
    # 中文字体（Windows 默认 Microsoft YaHei；非 Windows 需配置，Q4 已定默认值）。
    font: str = "Microsoft YaHei"
    # M2 只渲 modelspace（多布局 P2 预留，Q3 用户拍板）。
    layout: str = "modelspace"


class MinerUConfig(BaseModel):
    """MinerU 服务配置（docs/10 §1.2 / §3.2，M2 新增；端点实测）。"""

    endpoint: str = "http://127.0.0.1:8000"
    health_path: str = "/health"  # 实测存活（nssm MinerUService）
    parse_path: str = "/parse"  # 实测端点（openapi）：JSON body 传服务端 pdf_path
    parse_upload_path: str = "/parse_upload"  # 备选：multipart 上传（跨机/路径权限时切换）
    use_upload: bool = False  # false=/parse 服务端路径；true=/parse_upload multipart
    timeout_sec: int = 120
    backend: str = "pipeline"  # openapi 实测默认
    lang: str = "ch"  # openapi 实测默认


class OllamaConfig(BaseModel):
    """Ollama 服务配置（docs/10 §1.3 / §3.2，M2 新增；端点实测）。"""

    endpoint: str = "http://127.0.0.1:11434"
    model: str = "qwen3-vl:30b"  # 实测在 /api/tags（31.1B Q4_K_M，vision）
    timeout_sec: int = 300  # 30B 推理慢
    retry_max: int = 2  # 指数退避 1s/2s（06 §6.4）
    prompt_template: str = (
        "这是一张 CAD 图纸。请回答：1) 图纸类型（零件图/装配图/电气图/其他）；"
        "2) 主要结构与装配关系；3) 关键标注与技术要求；4) 标题栏内容（图号/图名/材料/比例）。"
        "若有标题栏，请用 JSON 输出关键项。"
    )


class VisionConfig(BaseModel):
    """视觉路聚合配置（docs/10 §3.2 D-M7，M2 新增）。"""

    render: RenderConfig = Field(default_factory=RenderConfig)
    mineru: MinerUConfig = Field(default_factory=MinerUConfig)
    ollama: OllamaConfig = Field(default_factory=OllamaConfig)


class CrossCheckConfig(BaseModel):
    """交叉校验配置（docs/11 §3.2 D-M25，M3 新增；对齐 06 §6.2 crosscheck.* 键）。

    M3 口径修订（D-M14/R20）：`rel_tolerance=0.02` 废止，改用 `abs_tolerance=0.01`
    （F3-3 口径 abs≤0.01 判一致）；07 §3.4 交叉一致率口径同步修订。
    """

    enabled: bool = True  # 交叉校验开关（06 §6.2 crosscheck.enabled）
    abs_tolerance: float = 0.01  # 绝对容差（F3-3 口径 abs≤0.01；D-M14）
    dimension_only: bool = True  # P0 仅校验尺寸数值（text 校验 P1 开）


class FusionConfig(BaseModel):
    """融合配置（docs/11 §3.2 D-M25，M3 新增；FusionService 构造默认实例）。"""

    cross_check: CrossCheckConfig = Field(default_factory=CrossCheckConfig)
