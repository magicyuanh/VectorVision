"""CLI 入口（M0 骨架，无业务逻辑）。

P0 命令（docs/06 §2）：`version` 与 `self-check` 在 M0 落地可用；
`analyze` / `batch` / `mcp` 为占位注册，业务实现自 M1/M3/P1 起。
stdout 纯净原则（docs/06 §2.4）：日志/进度一律走 stderr。
"""

from __future__ import annotations

import click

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
@click.option("--no-cache", is_flag=True, default=False, help="跳过结果缓存，强制重新分析。")
@click.option("--config", "config_path", type=click.Path(exists=True, dir_okay=False), default=None)
@click.option("--include-absolute-path", is_flag=True, default=False)
@click.option("--verbose", is_flag=True, default=False)
@click.option("--quiet", is_flag=True, default=False)
def analyze_cmd(
    dwg: str,
    mode: str,
    out_dir: str,
    no_cache: bool,
    config_path: str | None,
    include_absolute_path: bool,
    verbose: bool,
    quiet: bool,
) -> None:
    """分析单个 DWG/DXF 图纸，产出结构化 JSON（M3 实现，M0 占位）。"""
    click.echo("[warn] analyze 命令为 M0 占位，业务实现自 M3 起（docs/06 §2.2）", err=True)
    raise click.ClickException("analyze 尚未实现（M0 骨架阶段）")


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
