# PurrWatch 团队协作与代码规范

本文档约定本项目的分支管理、提交信息、PR 规范、代码风格与本地/CI 自动检查规则。所有成员在提交代码前请先阅读并遵守。

## 1. 分支规范

- `main`：受保护的主分支，始终保持可运行、可演示；禁止直接向 `main` 提交代码。
- 功能开发从最新 `main` 拉分支：
  - 功能：`feat/<成员>-<功能>`，例如 `feat/zhangsan-settings-api`
  - 修复：`fix/<成员>-<问题>`，例如 `fix/lisi-alert-time`
  - 文档：`docs/<成员>-<内容>`
  - 重构：`refactor/<成员>-<内容>`
  - 紧急修复：`hotfix/<问题>`
- 分支合入方式：通过 Pull Request 合入 `main`，要求 CI 全部通过且至少 1 人 Review。
- 同步主分支：`git pull --rebase origin main`，避免在功能分支上产生无意义的合并提交。
- 合并后及时删除已合入的功能分支。

## 2. 提交信息规范（Conventional Commits）

提交信息格式：

```text
<type>(<scope>): <subject>

[optional body]

[optional footer]
```

`<type>` 允许的值：

| type | 说明 |
|---|---|
| `feat` | 新功能 |
| `fix` | 修复问题 |
| `docs` | 文档变更 |
| `style` | 不影响逻辑的格式调整 |
| `refactor` | 重构（非新功能、非修复） |
| `perf` | 性能优化 |
| `test` | 测试相关 |
| `build` | 构建/依赖变更 |
| `ci` | CI/自动化配置变更 |
| `chore` | 其他杂项 |
| `revert` | 回滚提交 |

示例：

```text
feat(backend): 新增系统设置与 ROI 配置接口
fix(frontend): 修复回放时间轴标记偏移
docs(contracts): 补充设备操作限制接口说明
chore: 初始化团队协作与代码检查配置
```

提交信息会通过 commit-msg 钩子自动校验，不符合格式的提交会被拒绝。

## 3. PR 规范

### 3.1 PR 标题

- 与提交信息保持一致，使用 Conventional Commits 格式：`<type>(<scope>): <摘要>`。
- 示例：
  - `feat(backend): 新增系统设置与 ROI 配置接口`
  - `fix(frontend): 修复回放时间轴标记偏移`
  - `ci: 补充 PR 规范与标题自动校验`
- 标题需清晰说明本次变更目的，避免 `update`、`修改`、`临时提交` 等模糊描述。
- 摘要避免以大写字母开头（如 `feat: add settings`），中文摘要不受限制。
- 一个 PR 只处理一个主题，避免把无关功能、重构和格式调整混在同一个 PR。
- PR 标题会由 CI 中的 `pr-title` 任务自动校验，不符合规范时无法合并。

### 3.2 PR 内容

创建 PR 时必须按 `.github/pull_request_template.md` 填写，正文必须说清楚下面 5 件事，不能只写“优化/完善/更新”等模糊描述：

1. **变更背景与目标**：说明为什么需要这次改动，解决什么问题，关联需求或 Issue。
2. **改了什么**：按模块列出文件、接口、数据或逻辑变化；行为变化必须写“改前 → 改后”，接口变化要列出接口/字段或对应契约文档。
3. **改完后的实际效果**：说明系统/页面/接口/设备现在能做什么、行为有什么变化；给出操作步骤、演示步骤或请求/响应示例，不能只写“已实现”“已优化”。
4. **验证方式与结果**：写明实际执行的命令、测试数量/结果、手工验证步骤；前端页面改动需附截图。
5. **影响范围与兼容性**：说明对接口、数据库、契约文档、前端、固件、部署与兼容性的影响；无影响也必须写明“无运行时影响，仅修改……”等原因。

同时填写关联 Issue、未完成项/风险/回滚说明与自检清单。示例对比：

不合格：

```text
新增水盆倾倒判断，优化提醒逻辑。
```

合格：

```text
改了什么：在 ingest_ai_zone 的水盆离开流程中补充重量变化融合判断。
改前：水盆区域离开时只要重量下降 ≥3g 就生成疑似饮水事件；
改后：下降 ≥100g 生成 anomaly_bowl_tipped 事件和 critical 告警，不再生成饮水事件。
实际效果：AI 上报水盆区域离开且重量下降 ≥100g 时，后台生成事件并通过 WebSocket 推送告警。
验证方式：运行 pytest，28 passed；新增用例覆盖 100g 边界、告警去重和恢复场景。
影响范围：新增 activity_records 表，已同步更新 docs/contracts/db_schema.md 与 api.md。
```

PR 正文会由 CI 中的 `pr-body` 任务检查章节是否齐全、是否为空；是否能让人看懂实际改动和效果仍需 Review 人确认。

### 3.3 合并要求

- 必须从最新 `main` 拉取的功能分支发起 PR，禁止直接向 `main` 提交。
- CI 全部通过（含 PR 标题校验、PR 正文校验、后端 Ruff 与 pytest、前端 ESLint/Prettier/构建）。
- 至少 1 名其他成员 Review 通过。
- 合并后删除已合入的功能分支。

## 4. 本地开发与检查

### 4.1 一次性安装

在项目根目录执行（Windows PowerShell）：

```powershell
uv venv .venv
uv pip install --python .venv\Scripts\python.exe -r backend\requirements-dev.txt
npm --prefix frontend install
.venv\Scripts\pre-commit.exe install --hook-type pre-commit --hook-type commit-msg
```

安装 hook 后：
- 每次 `git commit` 前会自动运行 Ruff、ESLint、Prettier 与基础文件检查。
- 提交信息会自动按 Conventional Commits 校验。
- 不允许直接提交到 `main`。

### 4.2 手动执行检查

后端（在项目根目录）：

```powershell
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
.\.venv\Scripts\python.exe -m pytest -c backend\pytest.ini backend\tests
```

前端（在项目根目录）：

```powershell
npm --prefix frontend run lint
npm --prefix frontend run format:check
npm --prefix frontend run build
```

快速修复：

```powershell
.\.venv\Scripts\ruff.exe check . --fix
.\.venv\Scripts\ruff.exe format .
npm --prefix frontend run lint:fix
npm --prefix frontend run format
```

### 4.3 全量检查

```powershell
.\.venv\Scripts\pre-commit.exe run --all-files
```

> 注意：`no-commit-to-branch` 钩子会阻止在 `main` 上提交，因此全量检查建议在功能分支执行；若确实需要在 `main` 上做只读检查，可临时设置 `$env:SKIP='no-commit-to-branch'`。

## 5. 代码风格约定

- Python：Ruff 负责 lint 与格式化，行宽 120，遵循 `.editorconfig`。
- 前端：ESLint（vue3 推荐规则）+ Prettier，行宽 120，无分号、单引号。
- 所有文本文件统一 UTF-8、LF 换行、文件末尾保留空行。
- 不提交 `data/`、`storage/` 下的运行数据，不提交密钥或 `.env`。
- 接口改动需同步更新 `docs/contracts/` 下对应契约文档。

## 6. CI 自动检查

`.github/workflows/ci.yml` 会在每次 push 与 Pull Request 时运行：

- PR 标题：校验是否符合 Conventional Commits 规范。
- PR 正文：校验必填章节是否齐全且非空。
- 后端：Ruff lint、Ruff 格式检查、pytest。
- 前端：ESLint、Prettier 格式检查、生产构建。

CI 未通过的分支不允许合并。
