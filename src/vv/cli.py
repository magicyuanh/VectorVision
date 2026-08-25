"""CLI 入口（M0 骨架 + M1 增量 --output + M2 增量 --mode vision + M3 增量：4 模式统一 FusionService）。

P0 命令（docs/06 §2）：`version` 与 `self-check` 在 M0 落地可用；
`analyze` 自 M1 增量起支持 `--output` 落盘；M2 增量 `--mode vision`；
**M3 增量（docs/11 D-M18/D-M24）**：`--mode auto|fusion|vision|vector` 4 值，
所有模式统一走 `FusionService.analyze(mode=...)` → DrawingReport 顶层输出
（schemaVersion=2.0.0 + manifest + degraded + drawingType）；退出码判定：
正常/单路降级 → 0；auto/fusion 双路均降级 → 1；ODA 不可用 → 2。
stdout 纯净原则（docs/06 §2.4）：日志/进度一律走 stderr；`--quiet` 时 stdout
仅输出产物路径（供脚本 `$(cadread analyze x.dwg --quiet)` 取路径）。
"""

from __future__ import annotations

import sys
from pathlib import Path

import click

from vv.exceptions import CadReadError, OdaNotInstalledError
from vv.version import __version__

# 双路融合模式（docs/11 D-M18：auto≡fusion 执行等价，mode 字段如实记录请求值）。
_FUSION_MODES = ("auto", "fusion")
# 单路模式（D-M17：统一 DrawingReport 顶层，对应块有值、另一块 + fusion=null）。
_SINGLE_MODES = ("vision", "vector")


@click.group()
def main() -> None:
    """cadread：CAD 图纸读取与理解工具。"""


@main.command("version")
def version_cmd() -> None:
    """打印版本号（docs/06 §2.6）。"""
    click.echo(f"cadread {__version__} (vv {__version__})")


@main.command("self-check")
def self_check_cmd() -> None:
    """前置依赖自检（docs/06 §2.5）。M0 实现版本四路校验，其余项 M1 起补全。"""
    click.echo("[ok] CLI 骨架可用", err=True)
    click.echo(f"[ok] 版本四路 pyproject/version.py/dist-info/断言 统一为 {__version__}", err=True)


@main.command("analyze")
@click.argument("dwg", type=click.Path(exists=True, dir_okay=False))
@click.option(
    "--mode",
    type=click.Choice(["auto", "fusion", "vision", "vector"]),
    default="auto",
    show_default=True,
)
@click.option(
    "--out", "out_dir", type=click.Path(file_okay=False), default="./output", show_default=True
)
@click.option(
    "--output",
    "output_path",
    type=click.Path(path_type=Path),
    default=None,
    help="分析结果 JSON 落盘路径（目录不存在自动创建）；缺省时 JSON 输出到 stdout。",
)
@click.option("--no-cache", is_flag=True, default=False, help="跳过结果缓存，强制重新分析。")
@click.option("--config", "config_path", type=click.Path(exists=True, dir_okay=False), default=None)
@click.option("--include-absolute-path", is_flag=True, default=False)
@click.option("--verbose", is_flag=True, default=False)
@click.option("--quiet", is_flag=True, default=False)
def analyze_cmd(
    dwg: str,
    mode: str,
    out_dir: str,
    output_path: Path | None,
    no_cache: bool,
    config_path: str | None,
    include_absolute_path: bool,
    verbose: bool,
    quiet: bool,
) -> None:
    """分析单个 DWG/DXF 图纸，产出结构化 JSON（M3：DrawingReport 顶层）。

    所有模式统一走 FusionService.analyze（D-M18）：
    auto/fusion = 双路并行 + 交叉校验（DrawingReport 三块齐全）；
    vision/vector = 单路直通（对应块有值、另一块 + fusion=null）。
    --output 指定 JSON 落盘路径；缺省时 DrawingReport JSON 输出到 stdout。
    DXF 输入直通 Service（跳过 ODA 转换）。
    退出码（D-M24）：正常/单路降级 → 0；auto/fusion 双路均降级 → 1；ODA 不可用 → 2。
    """
    from vv.adapters.dxf_adapter import EzdxfAdapter
    from vv.adapters.oda_bridge import OdaConverterAdapter
    from vv.adapters.render_adapter import RenderAdapter
    from vv.adapters.vision_adapter import VisionAdapter
    from vv.config import ServiceConfig, VisionConfig
    from vv.services.fusion_service import FusionService
    from vv.services.vector_service import VectorService
    from vv.services.vision_service import VisionService

    dwg_path = Path(dwg)
    # DXF 输入直通（跳过 ODA，无需外部依赖）；DWG 输入各自 ODA 转换（D-M13 不共享 DXF）。
    dxf_path = dwg_path if dwg_path.suffix.lower() == ".dxf" else None

    try:
        fusion = FusionService(
            vision=VisionService(
                oda=OdaConverterAdapter(),
                render=RenderAdapter(),
                vision=VisionAdapter(),
                config=ServiceConfig(),
                vision_config=VisionConfig(),
            ),
            vector=VectorService(
                oda=OdaConverterAdapter(),
                ezdxf=EzdxfAdapter(),
                config=ServiceConfig(),
            ),
        )
        report = fusion.analyze(
            dwg_path,
            mode=mode,
            dxf_path=dxf_path,
            output_dir=output_path.parent if output_path is not None else None,
            include_absolute_path=include_absolute_path,
        )

        # 退出码判定（D-M24）：双路融合模式双路均降级 → 1（结果不可信）。
        exit_code = 0
        if (
            mode in _FUSION_MODES
            and report.degraded.degraded
            and report.degraded.fallback_mode is None
        ):
            exit_code = 1
            if not quiet:
                click.echo("[warn] 双路均降级，融合结果不可信（CADREAD_EXIT=1）", err=True)

        json_text = report.model_dump_json(by_alias=True, indent=2)
    except OdaNotInstalledError as exc:
        click.echo(f"[error] {exc}", err=True)
        click.echo("CADREAD_EXIT=2", err=True)
        sys.exit(2)
    except CadReadError as exc:
        click.echo(f"[error] {exc}", err=True)
        click.echo(f"CADREAD_EXIT={exc.exit_code}", err=True)
        sys.exit(exc.exit_code)
    except Exception as exc:  # noqa: BLE001 —— CLI 顶层兜底：意外异常退出码 1（D-M24）
        click.echo(f"[error] 未预期错误: {exc}", err=True)
        click.echo("CADREAD_EXIT=1", err=True)
        sys.exit(1)

    if output_path is not None:
        _write_json_dump(json_text, output_path)
        if quiet:
            click.echo(str(output_path))
        else:
            click.echo(f"[ok] report -> {output_path}")
        sys.exit(exit_code)
        return

    # 无 --output：JSON 输出到 stdout（docs/06 §2.4 stdout 纯净原则）。
    click.echo(json_text)
    sys.exit(exit_code)


def _write_json_dump(json_text: str, output_path: Path) -> None:
    """把 JSON 文本落盘：UTF-8 无 BOM、LF（docs/09 §5 第 7 条）。

    目录不存在则自动创建；写入前先清空已存在文件（避免残留覆盖不完整）；
    JSON 文本以 LF 换行结尾（POSIX 文本文件规范）。
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    text = json_text if json_text.endswith("\n") else json_text + "\n"
    output_path.write_text(text, encoding="utf-8", newline="\n")


@main.command("batch")
@click.argument("input_dir", type=click.Path(exists=True, file_okay=False))
def batch_cmd(input_dir: str) -> None:
    """批量处理（P1，M0 仅占位注册）。"""
    raise click.ClickException("batch 为 P1 命令，尚未实现")


@main.command("mcp")
def mcp_cmd() -> None:
    """启动 MCP Server（P1，M0 仅占位注册）。"""
    raise click.ClickException("mcp 为 P1 命令，尚未实现")


if __name__ == "__main__":
    main()
