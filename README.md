# VectorVision (vv)

**CAD 图纸读取与理解工具**：DWG/DXF → ODA 转换桥 → 双路提取（视觉理解 + 矢量精确）→ 融合输出 JSON。

> 文档齐全于 `docs/`（01~08）。架构与契约以 `docs/05_架构设计说明书.md`、`docs/06_接口契约.md` 为准。

## 状态

**M3 里程碑（双路融合）✅**：路径 B 精确提取（M1）+ 路径 A 视觉理解（M2）+ 双路融合
`FusionService` 交叉校验 → `DrawingReport` 顶层输出（schemaVersion=2.0.0 + manifest
+ degraded + drawingType）→ CLI `cadread analyze` 完整版（4 模式统一入口）。
业务逻辑按 docs/06 契约实现。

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
