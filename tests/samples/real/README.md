# 真连样本登记目录（docs/09 T05 / docs/07 §3.3 / docs/10 §9.3 / docs/11 §9.2）

本目录登记 **用户确认** 的真连核心样本（来源 OK，可用于内部测试）：

| 样本 | 类型/用途 | 期望值（固化） |
|---|---|---|
| `轴.dwg` | 机械轴类零件，6 尺寸 → F3-3 逐条核对；M2 视觉真连（REAL-19~21）；**M3 融合真连（REAL-23）** | measurement = [67.0, 30.0, 30.0, 32.0, 24.5, 36.0]；vision: annotations/answer 非空；fusion: summary 三态 + manifest 双路产物；**P1：verdict=unverifiable、coverage=null（C-1 短路，docs/13 §7.3）** |
| `压力机整机.dwg` | 整机装配图，18 尺寸 + 中文图层 + 布局≥2；M2 视觉真连；**M3 融合真连（REAL-24）** | dimensionCount=18；layoutCountMin=2；中文图层；INSERT 块引用 BOM 雏形（已知局限：无装配 BOM 图）；vision: 多布局只渲 ModelSpace（Q3）；融合交叉一致率口径 docs/07 §3.4；**P1：verdict=conflicted、level=low（Q5A）、coverage≈0.111（0/16/2，docs/13 §7.3）** |

**M2 视觉路说明（docs/10 §9.3）**：
- 复用同一批样本做视觉真连：渲染（RenderAdapter PNG+PDF 双产物）→ MinerU OCR（TextSpan）→ qwen3-vl 语义（Answer）。
- 已知局限（标注）：压力机整机多布局 M2 只渲 ModelSpace（Q3 用户拍板）；无装配 BOM 图（09 R9①）；`03矮柱灯.dwg` 不登记 real/（R9②）。
- 降级素材：7 张 PROXY 图沿用（R9③）——可作渲染/解析异常素材。

**M3 融合说明（docs/11 §9.2 REAL-23~25）**：
- FusionService 双路并行（D-M13）：两 Service 各自管理 DXF 转换/临时目录/降级（不共享 DXF）。
- 交叉校验口径（D-M14/R20）：`abs(delta) ≤ abs_tolerance`（0.01，F3-3）；一致率 = matched/(matched+conflict)（07 §3.4，≥95% 通过）。
- REAL-25：视觉服务不可用 → 顶层 degraded=true + fallbackMode=vector_only + 退出码 0（单路降级）；双路均降级 → 退出码 1。

**P1 融合语义增量（docs/13，v0.5.0）**：
- **一致率口径保持 Q1A**：`matched/(matched+conflict)` 不变（07 §3.4 / F-M2 / G5），missing 归覆盖率问题。
- **覆盖率 Q2A**：`coverage = (matched+conflict)/total`；total=0（C-1 短路）→ null。正确性 vs 完整性正交分离。
- **verdict Q3A**：`Confidence.verdict` ∈ {consistent, conflicted, unverifiable}——有配对 conflict=0 → consistent；有配对 conflict>0 → conflicted；无配对/降级/校验关闭 → unverifiable。
- **level 联动 Q5A**：overall 严格按 D-M16 公式不动；`verdict=conflicted → level=low`；其余按公式映射。
- **basis 文本 D-P5**：含「可配对 N/18（覆盖率 X%）」「M 项一致 K 项不一致」。
- **schemaVersion Q4A**：2.0.0 → 2.1.0（additive minor，与包版本 0.5.0 解耦）。
- 实跑形态：轴.dwg → unverifiable + coverage=null；压力机整机 → conflicted + coverage≈0.111（0/16/2）+ level=low；结合 F3-3 人工核对（DXF 全对）验证「0% 一致率 ≠ 图纸错误」。

**M3 Known Issues 登记（QA 真连实测，docs/07 §5.5）**：
- **REAL-23 轴.dwg**：MinerU 输出整页图像 Markdown 引用 `![](images/<sha256>.jpg)`，图片哈希被 `_extract_ocr_tokens` 当尺寸数字 → 6 尺寸全 needs_review、交叉一致率 0.0% 误报。**根因 = MinerU 整页图像引用（非多布局）**。C-1 增强后：过滤图片引用 → `crossCheck=[]` + notes「以路径 B 为准」（已真连验证）。
- **REAL-24 压力机整机.dwg**：annotations 仅 2 条（图片引用 + BOM 表格 HTML）；真实尺寸文字（1859.99 等）OCR 未读出；BOM 序号/材料牌号（45#/40Cr/6206CE）被当尺寸数字配对 → 18 needs_review + 354 vision_only 噪音。C-1 增强后：表格非尺寸数字过滤，真实尺寸数字保留参与配对。
- 处置：`FusionService._extract_ocr_tokens` 剔除图片引用 + HTML 表格按尺寸语义过滤 + C-1 短路语义扩展（annotations 有值但全为图片/表格 → crossCheck=[] + notes）；UT-FS-24~27 覆盖；pytest 全量 171 通过。

**P1 Known Issues 状态（docs/07 §5.5 / CHANGELOG [0.5.0]）**：两条 M3 Known Issue（REAL-23 一致率口径失真、REAL-24 置信度 0.5 同值）在 P1 迭代已解决（方案 docs/13_P1增量设计.md）——新增 coverage 覆盖率指标 + verdict 语义枚举 + level 联动，一致率口径保持 Q1A 不变；UT-FS-28~33 覆盖。

**真实 DWG 不入 git**（.gitignore 已覆盖 `samples/`；本目录只放登记清单/README）。

真连冒烟运行方式（tests/smoke/test_convert_smoke.py + test_vision_smoke.py + **test_fusion_smoke.py**）：
样本优先从本目录读取；若缺失，自动回退到仓库根 `samples/`（开发期素材目录），
并断言真实文件存在（用户提供已确认）。
视觉冒烟前置：本机 MinerU :8000 与 Ollama :11434 可用（/health、/api/tags 探活）；
服务不可用时 skip 并标注（不给假绿，docs/10 §5 T05 纪律）。
