# VectorVision (vv)

**CAD 图纸读取与理解工具**：DWG/DXF → ODA 转换桥 → 双路提取（视觉理解 + 矢量精确）→ 融合输出 JSON。

> 文档齐全于 `docs/`（01~08）。架构与契约以 `docs/05_架构设计说明书.md`、`docs/06_接口契约.md` 为准。

## 状态

**v0.5.0（P1：口径与置信度语义）✅**：双路融合（M3）+ 交叉校验增强——`CrossCheckSummary` 新增 `coverage` 覆盖率（正确性/完整性正交）、`Confidence` 新增 `verdict` 三态（consistent/conflicted/unverifiable）解决"0.5 同值"语义张力；`DrawingReport` 顶层输出（schemaVersion=2.1.0 + manifest
+ degraded + drawingType + vision/vector/fusion 三块）→ CLI `cadread analyze` 完整版（4 模式统一入口）。
业务逻辑按 docs/06 契约实现；迭代历史见 CHANGELOG（v0.2.0 精确提取 → v0.3.0 视觉理解 → v0.4.0 双路融合 → v0.5.0 口径/置信度）。

## CLI 用法

```powershell
# 双路融合（默认 auto；fusion 执行等价）
cadread analyze 轴.dwg
cadread analyze 压力机整机.dwg --mode auto --output result.json

# 单路模式
cadread analyze 机械零件.dxf --mode vector
cadread analyze 轴.dwg --mode vision

# --quiet 时 stdout 仅输出产物路径（供脚本取路径）
$(cadread analyze 轴.dwg --output out.json --quiet)
```

退出码：正常/单路降级 `0`；auto/fusion 双路均降级 `1`；ODA 不可用 `2`。

## 环境准备

```powershell
cd D:\VectorVision
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

## ODA 安装（幂等，P0-1）

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_oda.ps1
```

## CLI 自检（M0 范围）

```powershell
cadread version
cadread self-check
```

## 版本四路守护

```powershell
python scripts/check_version.py
```

版本四路：`pyproject.toml` / `src/vv/version.py` / dist-info / 守护断言，四处必须一致（docs/04 §6.1）。
