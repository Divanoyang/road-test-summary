# AGENTS.md — Codex 维护约定

本文件供在本仓库工作的 AI 会话自动加载。skill 的运行流程见 SKILL.md，使用说明见 README.md。

## 代码修改

- 禁止临时生成脚本替代现有实现；修改逻辑直接改 `references/` 或 `scripts/`，保持 import 调用方式
- 分类关键词唯一来源是 `references/keyword_rules.py`（30 类）；SKILL.md 不维护关键词副本
- 安全类定义统一用 `references/keyword_rules.py` 的 `SAFETY_CATEGORIES`，禁止在别处重新硬编码

## 测试

- 改完必须跑：`python -B -m unittest discover -s tests -v`（系统 PATH 无 python 时用 Codex bundled python）
- 修改 `references/` 后先删 `references/__pycache__` 再测试，确保新代码被加载

## 版本与推送

- 语义化 tag；大版本更新前先给当前稳定版打 tag
- Codex 沙箱无法访问 github.com：commit/tag 在本地完成，推送由用户在自己 PowerShell 执行 `git push origin main --tags`

## 中间文件约定

- gen_doc 的 XML 与 process_stats 的相对路径 stats 固定写入本仓库目录
- 中间文件名必须带车辆/会话前缀；每次运行前清理 `part*.xml`、`doc*.xml`、`stats_*.json`、`batch*.xml`

## 相关目录（不在本仓库）

- `D:\Test dev\001-实车路测总结skill` 是项目工作区：原始数据、历史产物、`.workbuddy/memory/MEMORY.md` 项目记忆；该目录无 git，修改需提权

## Codex 安装与运行

- 本仓库通过目录联接（junction）安装为 Codex 技能：~/.codex/skills/road-test-summary → 本目录；在此处修改，WorkBuddy 与 Codex 两边同步生效
- lark-cli 推荐 npm 全局安装官方包 @larksuite/cli@1.0.98（npmmirror 源），进 PATH 即被 which 命中；WorkBuddy 连接器目录（~/.workbuddy/binaries/node/cli-connector-packages/lark-cli.cmd）仅作回退；查找顺序为 LARK_CLI 环境变量 → PATH → WorkBuddy 连接器目录
- Codex 沙箱默认拦截外网与家目录遍历：调用 lark-cli 的命令（process_stats、gen_document、run_post_write_check）必须提权执行
