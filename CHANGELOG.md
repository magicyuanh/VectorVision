# Changelog

本项目版本号遵循语义化版本 SemVer 2.0（docs/04 §6.2）。
版本号四路统一纪律见 docs/04 §6.1：pyproject.toml / src/vv/version.py / dist-info / 守护断言，四处必须一致。

## [Unreleased]

## [0.1.0] - 2026-08-10

### Added
- 项目骨架：src 布局包 `vv`（CLI 入口 `cli.py`、`version.py`、分层目录 adapters/services/fusion/models）
- FusionService 规范位置为 `services/fusion_service.py`（docs/04 §4.1）；`vv/fusion/` 为薄再导出命名空间（同一实现，无重复代码）
- `pyproject.toml`：包元数据 + 构建配置 + 运行期依赖契约清单（click/httpx/pydantic/platformdirs/ezdxf，docs/04 §2.2）
- ODA File Converter 幂等安装脚本 `scripts/install_oda.ps1`（P0-1，DoD F1-1/F1-2，docs/04 §3.2）
- 版本四路守护断言 `scripts/check_version.py` + `tests/unit/test_version.py`（docs/04 §6.1 V4）
- CLI 骨架：`cadread version` / `cadread self-check`；`analyze`/`batch`/`mcp` 为占位（M1/M3/P1 实现）
- `.gitignore`：密钥/大模型/向量库索引/数据产物四类禁入（判据=可再生成的不入库）
- `tests/`：冒烟测试（包可导入、CLI 入口存在、版本四路）
