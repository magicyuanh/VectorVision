# VectorVision (vv)

**CAD 图纸读取与理解工具**：DWG/DXF → ODA 转换桥 → 双路提取（视觉理解 + 矢量精确）→ 融合输出 JSON。

> 文档齐全于 `docs/`（01~08）。架构与契约以 `docs/05_架构设计说明书.md`、`docs/06_接口契约.md` 为准。

## 状态

**M0 里程碑（骨架阶段）**：项目骨架 + 版本四路守护 + ODA 幂等安装脚本。
业务逻辑（转换/提取/融合）自 M1 起按 docs/06 契约实现。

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
