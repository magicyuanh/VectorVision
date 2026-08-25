# 真连样本登记目录（docs/09 T05 / docs/07 §3.3 / docs/10 §9.3 / docs/11 §9.2）

本目录登记 **用户确认** 的真连核心样本（来源 OK，可用于内部测试）：

| 样本 | 类型/用途 | 期望值（固化） |
|---|---|---|
| `轴.dwg` | 机械轴类零件，6 尺寸 → F3-3 逐条核对；M2 视觉真连（REAL-19~21）；**M3 融合真连（REAL-23）** | measurement = [67.0, 30.0, 30.0, 32.0, 24.5, 36.0]；vision: annotations/answer 非空；fusion: summary 三态 + manifest 双路产物 |
| `压力机整机.dwg` | 整机装配图，18 尺寸 + 中文图层 + 布局≥2；M2 视觉真连；**M3 融合真连（REAL-24）** | dimensionCount=18；layoutCountMin=2；中文图层；INSERT 块引用 BOM 雏形（已知局限：无装配 BOM 图）；vision: 多布局只渲 ModelSpace（Q3）；融合交叉一致率口径 docs/07 §3.4 |

**M2 视觉路说明（docs/10 §9.3）**：
- 复用同一批样本做视觉真连：渲染（RenderAdapter PNG+PDF 双产物）→ MinerU OCR（TextSpan）→ qwen3-vl 语义（Answer）。
- 已知局限（标注）：压力机整机多布局 M2 只渲 ModelSpace（Q3 用户拍板）；无装配 BOM 图（09 R9①）；`03矮柱灯.dwg` 不登记 real/（R9②）。
- 降级素材：7 张 PROXY 图沿用（R9③）——可作渲染/解析异常素材。

**M3 融合说明（docs/11 §9.2 REAL-23~25）**：
- FusionService 双路并行（D-M13）：两 Service 各自管理 DXF 转换/临时目录/降级（不共享 DXF）。
- 交叉校验口径（D-M14/R20）：`abs(delta) ≤ abs_tolerance`（0.01，F3-3）；一致率 = matched/(matched+conflict)（07 §3.4，≥95% 通过）。
- REAL-25：视觉服务不可用 → 顶层 degraded=true + fallbackMode=vector_only + 退出码 0（单路降级）；双路均降级 → 退出码 1。

**真实 DWG 不入 git**（.gitignore 已覆盖 `samples/`；本目录只放登记清单/README）。

真连冒烟运行方式（tests/smoke/test_convert_smoke.py + test_vision_smoke.py + **test_fusion_smoke.py**）：
样本优先从本目录读取；若缺失，自动回退到仓库根 `samples/`（开发期素材目录），
并断言真实文件存在（用户提供已确认）。
视觉冒烟前置：本机 MinerU :8000 与 Ollama :11434 可用（/health、/api/tags 探活）；
服务不可用时 skip 并标注（不给假绿，docs/10 §5 T05 纪律）。
