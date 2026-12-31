# CoderMantle

**切换编程助手，沿用熟悉的技能、工作流和记忆。**

[English](README.md) · [安装与卸载](docs/installation.md) · [工作流](docs/workflows.md) · [共享记忆与隐私](docs/memory.md) · [架构](docs/architecture.md)

在同一台 Mac 上，Codex CLI、Claude Code 和 Pi 可以共享一套技能与开发规则。用一个客户端定位问题后，换到另一个客户端仍能沿用同一套排查方法。选择启用记忆后，还可以检索之前的讨论并核对原文。

**v0.1.0** 通过源码安装，面向使用 APFS 的 macOS。三个客户端都需要装在同一个用户账号下，使用默认目录。共享会话记忆默认关闭。

## 日常使用

| 任务 | 推荐工作流 |
| --- | --- |
| 翻译、简短解释 | 直接回答。 |
| 梳理一个未成形的需求 | 需要访谈时使用 Matt Pocock 的 `grilling`，沿用已经确认的结论。 |
| 修复可复现的 Bug | 使用 `diagnosing-bugs`，先复现、定位根因，再修复并重跑测试。 |
| 为已批准的设计列实施计划 | 按需读取 Superpowers 原版 `writing-plans`。 |
| 回忆上次讨论的设计决定 | 启用记忆后，助手能搜索本地归档并读取原文。 |

工作流依赖模型遵循指令。项目规则、工具权限和所选模型都会影响结果。可以通过[检查实际工具调用](docs/workflows.md#check-the-behavior)验证。

## 快速安装

准备好 [Python 3.11+](https://www.python.org/)、Git、三个客户端以及 [uv](https://docs.astral.sh/uv/) 或 [pipx](https://pipx.pypa.io/)。克隆仓库、安装命令行工具，再预览配置变更。已有源码时，在项目根目录跳过前两条命令。

```sh
git clone https://github.com/leocook/CoderMantle.git
cd CoderMantle
uv tool install .
codermantle init --dry-run
```

使用 pipx 时，将 `uv tool install .` 替换为 `pipx install .`。直接运行 `codermantle init` 也只会预览变更。

> **应用前请确认**
>
> 如果你已经在使用 `agent-skills`，请保留现有部署。两套工具需要写入相同的客户端入口，建议在独立的 macOS 用户账号中试用。
>
> 如果希望共享历史对话，请先看[记忆接入说明](docs/memory.md)。下方步骤只安装技能和工作流。

退出三个客户端，核对预览后再应用变更。

```sh
codermantle init --apply
codermantle status
codermantle doctor
codermantle manual
```

重新启动客户端，在对应的对话输入框里试一条手动命令。

| 客户端 | 示例 |
| --- | --- |
| Codex CLI | `$writing-plans 重试方案已经批准，只列实施步骤。` |
| Claude Code | `/writing-plans 重试方案已经批准，只列实施步骤。` |
| Pi | `/skill:writing-plans 重试方案已经批准，只列实施步骤。` |

## 初始版本

| 组件 | 版本 | 接入方式 |
| --- | --- | --- |
| [Matt Pocock Skills](https://github.com/mattpocock/skills) | 1.3.2 | 27 个技能，遵循上游元数据声明的自动调用限制。 |
| [Superpowers](https://github.com/obra/superpowers) | 7.1.0 | 15 个技能名和 1 个总入口。原版技能保留在自动扫描目录之外。 |
| [Episodic Memory](https://github.com/obra/episodic-memory) | [1.6.0，锁定提交](https://github.com/obra/episodic-memory/commit/7e06519357777badd7a115d2014a7ef845904310) | 可选。共享本地归档、关键词与向量检索、原文读取。自动摘要保持关闭。 |

## 后续维护

| 命令 | 用途 |
| --- | --- |
| `codermantle check` | 检查上游发布，默认候选为发布满七天的正式版。 |
| `codermantle update all` | 列出拟更新的组件，等待终端内人工确认。 |
| `codermantle rollback` | 预览回退到上一组受管版本。 |
| `codermantle uninstall` | 预览撤销受管入口。历史对话保留在磁盘上。 |

升级和回退保留其他工具添加的 Claude Code 钩子、权限、环境变量以及指令区块外的文字。卸载时只撤销本次安装添加的内容。若检测到受管项缺失或操作期间有其他程序同时写入，请先[核对冲突](docs/troubleshooting.md#shared-client-files)。

安装和检查更新时需要联网。助手调用工具找回的历史片段可能进入你选择的模型提供商的上下文。

[更新和安全卸载](docs/installation.md) · [迁移到新 Mac](docs/migration.md) · [常见问题](docs/troubleshooting.md)

## 参与项目

[贡献指南](CONTRIBUTING.md) · [安全说明](SECURITY.md) · [验收范围](docs/verification.md) · [版本记录](CHANGELOG.md) · [MIT 许可证](LICENSE) · [第三方声明](THIRD_PARTY_NOTICES.md)
