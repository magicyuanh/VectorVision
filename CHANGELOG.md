# Changelog

本项目版本号遵循语义化版本 SemVer 2.0（docs/04 §6.2）。
版本号四路统一纪律见 docs/04 §6.1：pyproject.toml / src/vv/version.py / dist-info / 守护断言，四处必须一致。

## [Unreleased]

## [0.5.0] - 2026-08-26

### Added
- **P1 覆盖率指标（Q2A/D-P2）**：`CrossCheckSummary.coverage: float | None` = `(matched + conflict) / total`；`total=0`（C-1 短路）→ `null`——正确性（一致率）与完整性（覆盖率）正交分离，根治「一致率口径 missing 失真」（docs/13 D-P2）
- **P1 置信度语义枚举（Q3A/D-P3）**：`Confidence.verdict` ∈ {`consistent`, `conflicted`, `unverifiable`}——有配对 conflict=0 → consistent；有配对 conflict>0 → conflicted；无配对/降级/校验关闭 → unverifiable——根治「置信度 0.5 同值」（docs/13 D-P3）
- **P1 level 联动（Q5A/D-P4）**：`verdict=conflicted → level="low"`（overall 仍按 D-M16 公式不动，防口径漂移）
- `SCHEMA_VERSION` 2.0.0 → **2.1.0**（Q4A/D-P6，additive minor：coverage + verdict 两个新字段；与包版本 0.5.0 解耦）
- `basis` 文本增强（D-P5）：含覆盖率与语义（如「vision+vector 双源，可配对 2/18（覆盖率 11.1%），0 项一致 2 项不一致」）；`fusion.notes` 同步
- `_build_manifest` cross_check note 补充 coverage
- 测试：UT-FS-28~33（6 条，docs/13 §7.2）+ 模型层 coverage/verdict 序列化断言（O8 null 不省略键）+ IT-11/12 补字段 + REAL-23/24 真连冒烟按新语义断言；pytest 全量通过；ruff/mypy strict 通过

### Changed
- 版本 0.4.0 → 0.5.0（P1 一致率口径 + 置信度语义，语义化版本 MINOR 升级；docs/04 §6.1 版本四路同步）
- **一致率口径保持 Q1A**：`交叉一致率 = matched / (matched + conflict)` 不变（07 §3.4 / F-M2 / G5），missing 归覆盖率问题，不计入一致率分母
- `Confidence.level` 语义修订（Q5A）：verdict=conflicted 时强制 low（原纯公式映射）
- 05/06/07 契约文档同步 P1 语义（与实现同 commit，对齐 09 §1.3 纪律）

### Fixed
- **Known Issue ①「一致率口径 missing 失真」已解决**（docs/13 方案）：新增 coverage 覆盖率指标 + G5 判定注「先看覆盖率判断是否可判定，再适用一致率 gate」；压力机整机 0/16/2 → coverage=0.111 明确表达「18 项里仅 2 项可配对判定」，0% 一致率不再被误读为「图纸数值全错」（F3-3 人工核对 DXF 全对）
- **Known Issue ②「置信度 0.5 同值」已解决**（docs/13 方案）：新增 verdict 枚举区分「全冲突（conflicted → level=low 人工复核）」与「无数据/降级（unverifiable → 0.5 中性）」；下游程序可据 verdict 做可信度门控

### Known Issues（P1 评估，不实现）
- 无（两条 P1 张力已在本版本解决；[0.4.0] Known Issues 两条状态更新为已解决）

## [0.4.0] - 2026-08-26

### Added
- **M3 双路融合**：`FusionService`（`src/vv/services/fusion_service.py`）统一入口（D-M18）——auto/fusion 双路并行（`ThreadPoolExecutor(max_workers=2)`，D-M13）+ 交叉校验 + 置信度；vision/vector 单路直通
- `DrawingReport` 顶层输出（D-M17/D-M19/D-M20）：所有模式统一（schemaVersion=2.0.0 + meta + mode + manifest + degraded + drawingType + vision/vector/fusion）；单路模式另一块 + fusion=null
- `SCHEMA_VERSION` 1.0.0 → 2.0.0（D-M19，与包版本 0.3.0 解耦；DrawingReport 顶层 breaking 变更走 semver major）
- 交叉校验（D-M14/D-M15）：OCR 数字 × DXF measurement 贪心最近值配对；`abs(delta) ≤ abs_tolerance`（默认 0.01，F3-3 口径；`rel_tolerance=0.02` 契约废止）判一致；三态 `CrossCheckSummary`（matched/missing/conflict，total 自动计算）；一致项不入表（05 §4.4.2）
- **置信度公式定稿（D-M16，防口径漂移）**：`overall = 0.5 + 0.5 × matched / (matched + conflict)`；无配对/降级 → 0.5 中性；`level ≥0.8 high / ≥0.5 medium / <0.5 low`
- `Manifest` 摘要级产物清单（D-M21：kind/source/count/note，不承诺中间文件路径）+ `degraded` 降级聚合（D-M20）+ `drawingType` 图类型结论（C-2 兜底，D-M23）
- CLI `--mode` 4 值（auto/fusion/vision/vector，R19：auto≡fusion 执行等价）；`--output` 落盘 / 缺省 stdout JSON（docs/06 §2.4 stdout 纯净原则）
- 退出码（D-M24/R22）：正常/单路降级 → 0；auto/fusion 双路均降级 → 1；ODA 不可用 → 2
- 配置模型：`CrossCheckConfig`（enabled/abs_tolerance/dimension_only）+ `FusionConfig`（D-M25）
- C-1 缓解（R26，不改渲染代码）：OCR 无数字短路 → `crossCheck=[]` + notes「尺寸核对以路径 B 为准」；C-3 修复：`VisionService._make_summary` JSON 感知
- 测试：UT-FS-01~23（23）+ test_fusion_models（14）+ IT-11/12 + REAL-23~25 融合真连冒烟（tests/smoke/test_fusion_smoke.py）；pytest 全量 **151 个**通过；ruff/mypy strict 通过；零新增依赖

### Changed
- 版本 0.3.0 → 0.4.0（M3 双路融合 + C-1 边界增强，语义化版本 MINOR 升级；docs/04 §6.1 版本四路同步）
- `rel_tolerance=0.02` → `abs_tolerance=0.01`（D-M14/R20，06 §6.5 / 07 §3.4 口径同步）
- 单路模式输出从裸 VisionReport/VectorReport → 统一 DrawingReport 顶层（R21，M2 裸 VisionReport 被取代）
- `.gitignore`：`models/` → `/models/`（原无锚定误伤 `src/vv/models/` Python 包源码，本次补提交 M1/M2 models 包）

### Fixed
- **C-1 边界增强（M3 收尾，REAL-23/24 Known Issue 归因）**：`_extract_ocr_tokens` 剔除 Markdown 图片引用 `![](...)`（图片哈希非图纸尺寸）；HTML 表格块按单元格尺寸语义过滤（含 mm/㎜/毫米/直径符号 øØφΦ/公差 ±/螺纹 M\d 的保留，BOM 序号/材料牌号忽略）；C-1 短路语义扩展——annotations 有值但全部为图片引用/表格 → `crossCheck=[]` + notes「尺寸核对以路径 B 为准」；UT-FS-24~27 新增；pytest 全量 **171 个**（170 passed + 1 smoke skip）；ruff/mypy strict 通过；轴.dwg 真连验证 `crossCheck=[]` + notes 注明（原 6 needs_review）

### Known Issues（P1 评估，不实现）
> **P1（v0.5.0）两条均已解决（方案 docs/13_P1增量设计.md，Q1A/Q2A/Q3A/Q5A/Q4A）**，详见 [0.5.0] Fixed。
- **一致率口径**：`交叉一致率 = matched / (matched + conflict)` 中 missing（vision_only+vector_only）不计分母致失真——轴.dwg/压力机整机场景大量缺失时一致率仍可能「虚高/虚低」；P1 评估把 missing 占比（如 missing/(matched+conflict+missing)）作为质量信号输出，辅助判断「OCR 覆盖不足」而非仅看配对一致率。**→ 已解决：Q2A 新增 coverage=(matched+conflict)/total，正确性/完整性正交分离（Q1A 保持一致率口径不变）**
- **置信度语义张力**：`overall = 0.5 + 0.5 × matched/(matched+conflict)` 中 conflict>0 与「无配对」两种情况都输出 0.5，语义混淆（前者是「有冲突需复核」，后者是「无信息中性」）；P1 建议区分：无配对 → 0.5 中性（现状）；conflict>0 → 按冲突占比下调或标记 needs_review 态，避免把「有冲突」误读为「中等可信」。**→ 已解决：Q3A 新增 verdict 枚举（consistent/conflicted/unverifiable）+ Q5A level 联动（conflicted → level=low）**

## [0.3.0] - 2026-08-25

### Added
- **M2 路径 A 视觉理解**：`cadread analyze --mode vision` 产出 VisionReport（渲染 → MinerU OCR + qwen3-vl 语义，双子路独立降级）
- `RenderAdapter`（`src/vv/adapters/render_adapter.py`）：ezdxf drawing add-on + matplotlib 同一 Figure 双导出 PNG+PDF（docs/10 D-M2/D-M3）；只渲 ModelSpace（多布局 P2 预留）
- `VisionAdapter` 实现（`src/vv/adapters/vision_adapter.py`）：`understand(png_path, pdf_path, question)` / `extract_annotations(pdf_path)` / `check_health()`；MinerU 默认 `POST /parse`（服务端 pdf_path，`mineru.use_upload=true` 切 `/parse_upload`）；Ollama `/api/generate` retry_max=2 指数退避
- `VisionService.analyze(dwg_path, *, dxf_path=None)`（D-M9 签名修订）：渲染 → 双子路独立降级（mineru_unavailable / ollama_unavailable / render_failed / vision_service_unavailable）
- `VisionReport` / `Answer` / `TextSpan` / `BBox` / `ParseResult` / `HealthStatus` 数据模型（docs/10 §3.1，camelCase 序列化）
- `RenderConfig` / `MinerUConfig` / `OllamaConfig` / `VisionConfig` 配置模型（docs/10 §3.2 D-M7）
- `VisionUnavailableError(DependencyError)` exit_code=2（docs/10 §3.3 D-M8）
- matplotlib>=3.8 升为核心 dependencies（D-M11）；render extra 保留兼容名
- 测试：UT-REN-01~05 / UT-VIS-10~14 / UT-SVC-07~09 / IT-09,10 / REAL-19~22（真连冒烟）
- `cadread analyze --output PATH`：分析结果 JSON 落盘（UTF-8 无 BOM、ensure_ascii=False、indent=2、LF；目录不存在自动创建）；`--quiet` 时 stdout 仅输出产物路径（供脚本取路径）。DXF 输入直通 `VectorService`（跳过 ODA 转换）；DWG 输入 ODA 不可用时报 `CADREAD_EXIT=2`。完整 DrawingReport/schemaVersion/manifest 仍为 M3 范围（docs/06 §2.2）

### Changed
- 版本 0.2.0 → 0.3.0（M2 视觉理解 + analyze --output，语义化版本 MINOR 升级；docs/04 §6.1 版本四路同步）

## [0.2.0] - 2026-08-10

### Added
- ODA 转换桥 `src/vv/adapters/oda_bridge.py`：DWG→DXF（ACAD2018 目标版本），`fmt` 白名单收窄为 `{DXF}`（PDF 传参抛 `ConversionError`），转换产物轮询等待 + 幂等
- ezdxf 五提取器 `src/vv/adapters/dxf_adapter.py`：图层（F2-2）、文字、尺寸、块引用、实体统计（F3-1~F3-5）
- `VectorService.analyze`（`src/vv/services/vector_service.py`）：三级降级（ODA→ezdxf→纯几何统计），输出 `VectorReport` 中间对象
- 测试样本自产：`tests/samples/make_samples.py` + `tests/samples/generated/*.dxf`（assembly_multi/chinese_annot/corrupt/empty/image_only/mech_part）
- 真连样本登记：`tests/samples/real/README.md` 登记用户确认的 `轴.dwg` + `压力机整机.dwg`（真实 DWG 不入库，开发期素材放 `samples/`）
- 命名对齐：docs/01/04/05/06/07 路径与类名统一到 `src/vv` 实际布局（`cadread/...` → `src/vv/...`，含 05 §2.1 107 行对齐注）
- 真连冒烟 `tests/smoke/test_convert_smoke.py`：ODA 真连转换 + 五提取器弱版断言（T05 收口）

### Changed
- 版本 0.1.0 → 0.2.0（M1 新增功能，语义化版本 MINOR 升级；docs/04 §6.1 版本四路同步）

### Fixed
- ODA PDF 输出不支持处理：`convert()` `fmt` 白名单 `{DXF}`，PDF 传参明确报错而非静默/半支持（docs/06 §3.1 R13）
- `.gitignore` 补 `/samples/`：用户真实 DWG 开发期素材不入库，不误伤 `tests/samples/`（程序化样本 + 登记清单）

### Removed
- PDF 渲染分支（M2 渲染路线负责）：删除 PDF fmt 相关 convert 分支与冒烟用例 2「自产 DXF 转 PDF」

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
