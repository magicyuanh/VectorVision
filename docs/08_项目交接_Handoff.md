# VectorVision · 项目交接文档（Handoff）

> **用途**：跨会话恢复项目上下文。重开对话框时，让 AI 先读本文件即可无缝接续。
> **最后更新**：2026-08-10（v1.0）

---

## 1. 一句话定位

**VectorVision（简称 vv）= CAD 图纸读取与理解工具**（另起炉灶新项目）：DWG/DXF → ODA 转换桥 → 双路提取（视觉理解 + 矢量精确）→ 融合输出 JSON。

## 2. 项目基本信息

| 项 | 值 |
|---|---|
| 项目名 | VectorVision（用户选定，英文，双路语义：Vector 矢量 + Vision 视觉） |
| 项目简称 | vv |
| 开发目录 | `D:\VectorVision` |
| 文档目录 | `D:\VectorVision\docs`（7 份文档已齐全） |
| 立项日期 | 2026-08-10 |
| 当前阶段 | **文档阶段完成，待用户拍板后进 M0 编码** |

## 3. 核心决策（已确认）

- **双路径都要**：
  - 路径 A 视觉理解：DWG→PDF → 复用现有 MinerU(:8000) + Ollama Qwen3-VL:30B（薄封装 VisionAdapter，不重复实现融合）
  - 路径 B 精确提取：DWG→DXF(ACAD2018) → ezdxf 提取尺寸/BOM/图层/实体统计
- **默认双路融合 + 交叉校验**（OCR 数字 vs DXF 尺寸值，不一致标记待复核）+ 降级策略
- **转换桥**：ODA File Converter（免费、winget 可装、R2.5~2025 全版本）——**用户机器未装**
- **不直接解析 DWG 二进制**：LibreDWG 处于 beta/GPLv3/R2010+ 实体静默跳过；纯 Python 库无活跃维护
- **复用现有资产**：MinerU + Qwen3-VL + （可选 P1）Dual-Extract-MCP

## 4. 决策清单状态（D1-D9）

| # | 事项 | 状态 | 推荐/已定 |
|---|---|---|---|
| D1 | 工具形态 | ⏳ **待用户拍板** | CLI 内核 + MCP 薄封装（P0 CLI，P1 加 MCP，Web 留 P2） |
| D2 | ODA 安装 | ⏳ 待执行 | winget 装（幂等可复现） |
| D3 | 输出 DXF 版本 | ✅ 已定 | ACAD2018（UTF-8、保留现代实体） |
| D4 | 视觉路对接 | ✅ 已定 | 先独立薄封装，P1 视情况切 Dual-Extract-MCP |
| D5 | 默认运行模式 | ✅ 已定 | 双路 auto + 交叉校验（mode 参数可降级） |
| D6 | 输出产物 | ✅ 已定 | P0 仅 JSON，P2 加图文报告 |
| D7 | Web 界面 | ✅ 已定 | 暂缓，P2 按反馈再定 |
| D8 | PDF 质量验证 | ✅ 已定 | P0 第一件事用真实图纸验证；不合格启用 ezdxf 渲染备选 |
| D9 | 测试样本 | ⏳ **用户待提供** | 3 张真实 DWG：机械零件（含尺寸）/ 装配多布局 / 含中文标注 |

## 5. 文档清单（D:\VectorVision\docs）

| # | 文档 | 作者 | 要点 |
|---|---|---|---|
| 01 | 方案设计_评审稿.md | 架构师 | 可行性结论 + 双路径选型 + 形态对比 + D1-D9 |
| 02 | 产品需求文档_PRD.md | 产品经理 | P0 15 项 / P1 6 项 / P2 4 项 |
| 03 | 验收清单_DoD.md | 产品经理 | **51 验收项**（P0 38 条必过门槛） |
| 04 | 项目开发方案.md | 架构师 | 技术栈 + 里程碑 M0~M3 + 版本四路纪律 + Git 约定 |
| 05 | 架构设计说明书.md | 架构师 | 分层架构（Adapter 只留缝）+ 数据模型字段级定义 + 时序图 + 降级矩阵 |
| 06 | 接口契约.md | 架构师 | CLI 参数/退出码 + Adapter/Service 契约 + 28 配置项 + P1 MCP 预留 |
| 07 | 测试方案.md | QA | 三层金字塔：UT 98 + IT 8 + 真连 18；真连/Fake 边界红线 |
| 08 | 项目交接_Handoff.md | 主理人 | 本文档 |

**一致性说明**（架构师显式声明，无冲突）：
- DoD「三份文档」扩展为六份（开工门槛）
- 新增 `self-check` / `version` 两个 P0 命令（补充非冲突）
- `--json` 为预留兼容参数；`schema_version` 独立于包版本

## 6. 下一步（等用户确认后执行）

1. 用户拍板 **D1**（工具形态）→ 说「按推荐」即默认 CLI 内核 + MCP 薄封装
2. 装 **ODA**：`winget install ODA.ODAFileConverter`（幂等脚本化）
3. 用户提供 **3 张真实 DWG**（D9）→ 真连验收 18 项的前提
4. 工程师进 **M0 里程碑**：git init + 项目骨架 + pyproject（版本四路）+ CHANGELOG + ODA 安装脚本（此阶段不写业务逻辑）

## 7. 用户开工门槛与纪律（铁律，务必遵守）

- **六份文档齐全 + 明确同意才动代码** —— 已达成（7 份），等用户「按推荐」/「同意」才进编码
- **先方案后代码**；审核任务只给建议不改代码（用户明确说「改」才改）
- **版本号四路统一纪律**：pyproject / version.py / dist-info / 守护断言，发布前必查（血泪教训：v1.1.1 只升 tag 其余 1.0.0 = 血缘撒谎）
- **真连 vs Fake 边界**：Fake 全绿 ≠ 可用，真连全绿 = 可用；历次 P1 bug 全是真连抓出（FastAPI 422、CLI -p 误传、MinerU 表块）
- **变更留痕**：CHANGELOG.md（新增/变更/修复/移除四段）+ 语义化版本号 + tag
- **Git 约定**：Conventional Commits + body 写 why + 原子提交；四类禁入 .gitignore（密钥/大模型/向量库索引/数据产物）
- **输出规范习惯**：UTF-8 无 BOM、相对路径、schema_version、置信度、SHA256 manifest（对齐 Dual-Extract-MCP）

## 8. 重开对话框恢复方式（给新会话的 AI）

> 用户说「恢复 vv 项目」或「继续 VectorVision」时：
> 1. 先读本文件（`D:\VectorVision\docs\08_项目交接_Handoff.md`）
> 2. 再读 `02_产品需求文档_PRD.md` 与 `03_验收清单_DoD.md`（如需细节）
> 3. 确认 D1/D9 状态（若用户尚未拍板，先请用户拍板再进编码）
> 4. 工作区记忆参考：`C:\Users\Administrator\WorkBuddy\2026-08-03-03-11-52\.workbuddy\memory\`（2026-08-10.md 有当日记录，MEMORY.md 有项目长期笔记）
