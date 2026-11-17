# 安装指南（分享给同事）

面向拿到本仓库访问权限的同事，约 10 分钟完成部署。

## 前置条件

- Windows（macOS/Linux 步骤相同，安装命令见 lark-cli 官方 README）
- Codex 或 WorkBuddy 任一（自带 Python 运行时即可，本 skill 无 pip 依赖）
- 飞书账号能访问目标测试记录表（数据权限跟账号走）

## 第 1 步：安装 lark-cli（官方 npm 包，推荐）

```powershell
# 国内网络建议先切 npmmirror（一次性）
npm config set registry https://registry.npmmirror.com

# 安装官方 CLI（与开发测试环境一致的版本）
npm install -g @larksuite/cli@1.0.98

# 验证
lark-cli --version   # 应输出 1.0.98
```

> **Windows 安装报错处理**：若 npm install 最后报 `ENOTEMPTY ... rmdir ...Temp/lark-cli-xxx`，
> 是安装脚本清理临时目录时与杀毒软件的竞态问题，npm 会回滚整个安装。改用两步：
>
> ```powershell
> npm install -g @larksuite/cli@1.0.98 --ignore-scripts
> node "$env:APPDATA\npm\node_modules\@larksuite\cli\scripts\install.js"
> ```
>
> 第二条即使末尾仍报同样的清理错误，只要输出过 `lark-cli v1.0.98 installed successfully` 即已成功，`lark-cli --version` 验证即可。

> 备选：`scoop install lark-cli`（v1.0.53）。注意两点：scoop 走 GitHub 下载，
> 公司网络可能不通；且 scoop 版（Go 构建）的令牌存储与 npm 版（Node 构建）不一致，
> 需要单独登录。**公司网络环境推荐一律走 npm 方式。**

## 第 2 步：登录认证（一次性）

```powershell
lark-cli auth login   # 浏览器弹出飞书授权页，用你自己的账号登录
lark-cli auth status  # 确认 user 身份 available
```

登录态存放在本机 `~/.lark-cli`，不依赖 WorkBuddy 或 Codex 应用本身。

## 第 3 步：安装 skill 本体

Codex 用户：

```powershell
git clone git@github.com:Divanoyang/road-test-summary.git "$env:USERPROFILE\.codex\skills\road-test-summary"
```

WorkBuddy 用户：

```powershell
git clone git@github.com:Divanoyang/road-test-summary.git "$env:USERPROFILE\.workbuddy\skills\road-test-summary"
```

私有仓库，需先由仓库 owner 在 GitHub 添加协作者权限。

## 第 4 步：验证

1. 新开一个 AI 会话，技能列表应出现 road-test-summary
2. 可选：`python -B -m unittest discover -s tests -v`（应 23 项全过）

## 注意事项

- **版本对齐**：统一用 1.0.98。`+cells-get` 的输出结构（`cell_styles.background_color` 等）是解析命脉，版本漂移有风险
- **无需 WorkBuddy 应用**：lark-cli 独立运行，认证独立存放
- **无 pip 依赖**：纯 Python 标准库
- **Codex 沙箱**：调用 lark-cli 的命令需提权执行（AI 会自动申请）
- **数据权限**：skill 能读哪些表取决于你飞书账号自身的权限，表没对你开放就读不了
- **位置覆盖**：可用 `LARK_CLI` 环境变量显式指定 lark-cli 路径（优先级最高）
