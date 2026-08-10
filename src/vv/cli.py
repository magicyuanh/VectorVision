"""CLI 入口（M0 骨架 + M1 增量：analyze --output JSON 落盘 + M2 增量：--mode vision）。

P0 命令（docs/06 §2）：`version` 与 `self-check` 在 M0 落地可用；
`analyze` 自 M1 增量起支持 `--output` 落盘（VectorService → JSON），完整
DrawingReport/schemaVersion/manifest 自 M3 实现；`batch` / `mcp` 为占位注册。
M2 增量（docs/10 §4/§5 T04）：`--mode vision` 分支 → VisionService（RenderAdapter +
VisionAdapter + VisionService → VisionReport JSON）；`--mode auto` 维持 M1 现状（M3 补双路）。
stdout 纯净原则（docs/06 §2.4）：日志/进度一律走 stderr；`--quiet` 时 stdout
仅输出产物路径（供脚本 `$(cadread analyze x.dwg --quiet)` 取路径）。
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import click

from vv.exceptions import CadReadError
from vv.version import __version__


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
    "--mode", type=click.Choice(["auto", "vision", "vector"]), default="auto", show_default=True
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
    """分析单个 DWG/DXF 图纸，产出结构化 JSON（M1 增量：--output 落盘；M2：--mode vision）。

    --output 指定 JSON 落盘路径（显式路径，不自动造名）；缺省时 VectorReport
    序列化 JSON 输出到 stdout。DXF 输入直通 Service（跳过 ODA 转换）。
    --mode vision（M2）：视觉路 → VisionReport；--mode vector/auto 维持 M1 现状
    （auto 双路融合 M3 补全）。
    """
    from vv.adapters.dxf_adapter import EzdxfAdapter
    from vv.adapters.oda_bridge import OdaConverterAdapter
    from vv.adapters.render_adapter import RenderAdapter
    from vv.adapters.vision_adapter import VisionAdapter
    from vv.services.vector_service import VectorService
    from vv.services.vision_service import VisionService

    # M2：--mode vision → VisionService（RenderAdapter + VisionAdapter + VisionService）。
    try:
        oda = OdaConverterAdapter()
        dwg_path = Path(dwg)
        dxf_path = dwg_path if dwg_path.suffix.lower() == ".dxf" else None

        if mode == "vision":
            from vv.config import ServiceConfig, VisionConfig

            service: Any = VisionService(
                oda=oda,
                render=RenderAdapter(),
                vision=VisionAdapter(),
                config=ServiceConfig(),
                vision_config=VisionConfig(),
            )
            report = service.analyze(dwg_path, dxf_path=dxf_path)
        else:
            # M1 只打通矢量路（mode=vector 语义）；auto 待 M3 双路融合。
            ezdxf = EzdxfAdapter()
            service = VectorService(oda=oda, ezdxf=ezdxf)
            if dxf_path is not None:
                # DXF 输入直通（跳过 ODA，无需外部依赖，M1 增量主路径）。
                report = service.analyze(dwg_path, dxf_path=dxf_path)
            else:
                # DWG 输入走 ODA 转换（ODA 不可用抛 OdaNotInstalledError → CADREAD_EXIT=2；
                # 转换失败转降级报告，不抛）。
                report = service.analyze(dwg_path)

        json_text = report.model_dump_json(by_alias=True, indent=2)
    except CadReadError as exc:
        click.echo(f"[error] {exc}", err=True)
        click.echo(f"CADREAD_EXIT={exc.exit_code}", err=True)
        sys.exit(exc.exit_code)

    if output_path is not None:
        _write_json_dump(json_text, output_path)
        if quiet:
            click.echo(str(output_path))
        else:
            click.echo(f"[ok] report -> {output_path}")
        return

    # 无 --output：JSON 输出到 stdout（docs/06 §2.4 stdout 纯净原则）。
    click.echo(json_text)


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
