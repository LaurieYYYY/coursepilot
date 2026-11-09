# StudyMate 项目 Guidance

开始开发前阅读 [StudyMate Blueprint](PolyU_StudyMate_Blueprint_v0.2.md)。Blueprint 定义产品范围和技术契约，本文件记录项目的工作协议。

## Git 版本管理 SOP

项目采用单人、本地优先的工作流。`main` 保持可运行，提交以可独立验收的改动为单位。涉及共享接口、数据迁移或较大重构时，先开短期任务分支，例如 `task/versioned-import`，验收通过后再合入 `main`。如已配置 private remote，收工前推送已验收的提交作为备份。

### 初始化与文件范围

首次提交前先设置 `.gitignore`，再检查准备纳入版本控制的文件。

| 纳入版本控制 | 保留在本地或部署环境 |
| --- | --- |
| 源码、测试、依赖配置、README、blueprint 和项目 guidance | 虚拟环境、Python 缓存、pytest 缓存 |
| 合成 fixtures、已核验且允许分发的 JSON、来源清单 | 原始资料 PDF、受限 Programme Requirement Document、个人资料 |
| SQLite 导入脚本和数据库重建说明 | 可从受版本控制的数据重建的 SQLite 文件、`.env`、Streamlit Secrets 和 API keys |

### 每张任务卡的交付流程

1. 开工前用 `git status --short` 检查工作区，把任务范围和验收条件交给 agent。
2. 交付后运行相关测试，并用 `git diff` 检查改动。真实课程数据变动时，核对修改的字段和官方来源。
3. 按文件暂存，用 `git diff --cached` 审查即将提交的内容。共享模型、受影响的 fixtures、调用方和测试随同一项变更提交。提交信息描述实际改动，例如 `Add shared data models and synthetic fixtures`。
4. 已推送的提交需要撤销时，用 `git revert` 创建一条可追踪的撤销记录。

### 里程碑

- `demo-ready` 标记通过彩排的版本。
- `submission` 标记实际用于生成和验证提交包的 commit。
- 打标签前从干净目录按 README 验证项目。当 SQLite 导入流程就绪后，里程碑版本应能用同版本的 JSON 和导入脚本重建 SQLite、运行测试并启动应用。

## 记录新的工作协议

每次和用户敲定一条可复用的项目协议后，提醒用户把它写进本 guidance，并指出建议记录的具体约定。涉及产品范围或技术契约的决定，同时指出 blueprint 中需要同步的章节。
