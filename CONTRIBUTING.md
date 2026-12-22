# PurrWatch 团队协作与代码规范

本文档约定本项目的分支管理、提交信息、代码风格与本地/CI 自动检查规则。所有成员在提交代码前请先阅读并遵守。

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

## 3. 本地开发与检查

### 3.1 一次性安装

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

### 3.2 手动执行检查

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

### 3.3 全量检查

```powershell
.\.venv\Scripts\pre-commit.exe run --all-files
```

> 注意：`no-commit-to-branch` 钩子会阻止在 `main` 上提交，因此全量检查建议在功能分支执行；若确实需要在 `main` 上做只读检查，可临时设置 `$env:SKIP='no-commit-to-branch'`。

## 4. 代码风格约定

- Python：Ruff 负责 lint 与格式化，行宽 120，遵循 `.editorconfig`。
- 前端：ESLint（vue3 推荐规则）+ Prettier，行宽 120，无分号、单引号。
- 所有文本文件统一 UTF-8、LF 换行、文件末尾保留空行。
- 不提交 `data/`、`storage/` 下的运行数据，不提交密钥或 `.env`。
- 接口改动需同步更新 `docs/contracts/` 下对应契约文档。

## 5. CI 自动检查

`.github/workflows/ci.yml` 会在每次 push 与 Pull Request 时运行：

- 后端：Ruff lint、Ruff 格式检查、pytest。
- 前端：ESLint、Prettier 格式检查、生产构建。

CI 未通过的分支不允许合并。
