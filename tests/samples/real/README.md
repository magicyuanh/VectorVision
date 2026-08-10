# 真连样本登记目录（docs/09 T05 / docs/07 §3.3）

本目录登记 **用户确认** 的真连核心样本（来源 OK，可用于内部测试）：

| 样本 | 类型/用途 | 期望值（固化） |
|---|---|---|
| `轴.dwg` | 机械轴类零件，6 尺寸 → F3-3 逐条核对 | measurement = [67.0, 30.0, 30.0, 32.0, 24.5, 36.0] |
| `压力机整机.dwg` | 整机装配图，18 尺寸 + 中文图层 + 布局≥2 | dimensionCount=18；layoutCountMin=2；中文图层；INSERT 块引用 BOM 雏形（已知局限：无装配 BOM 图） |

**真实 DWG 不入 git**（.gitignore 已覆盖 `samples/`；本目录只放登记清单/README）。

真连冒烟运行方式（tests/smoke/test_convert_smoke.py）：
样本优先从本目录读取；若缺失，自动回退到仓库根 `samples/`（开发期素材目录），
并断言真实文件存在（用户提供已确认）。
