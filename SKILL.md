---
name: road-test-summary
description: 路测跟车记录提炼汇总。从飞书电子表格中读取多个 sheet 页的"现象描述"列，按问题类型分类，识别城区/高速区域标记，生成结构化飞书云文档。当用户提到"路测跟车记录""HSA问题记录""现象描述提炼""跟车问题汇总"或给出飞书表格链接要求提炼汇总时使用。
agent_created: true
---

# 路测跟车记录提炼汇总

从飞书知识库中的电子表格提取路测跟车问题，按现象描述分类汇总，生成结构化飞书文档。

## 前置条件

- lark-cli 已安装并完成认证（`lark-cli auth status` 确认）
- 飞书连接器已连接

## ⚠️ 执行规则

**必须直接运行 `scripts/` 下的脚本文件，绝对禁止自己生成新脚本。**

脚本已内置飞书数据读取、分类、过滤、自检全部逻辑。自己生成脚本会遗漏关键步骤（空描述过滤、版本号过滤、goodcase 排除、背景色覆盖、TOP 10 排名等），导致文档出错。

## 输入

- 飞书 spreadsheet 链接（或 wiki 链接，需先解析为 spreadsheet token）
- 指定要处理的 sheet 页名称列表（如 0801-CA056、0801-CA073 等）

## 输出

一份飞书云文档，包含：

1. **总览** — 各车汇总表（车辆、测试路线、总数、城区、高速、主要问题类型），合计行标注 goodcase 数量
2. **Goodcase 场景汇总** — 列出柠檬绿底色标记的正面评价场景（车辆、行号、区域、表现描述），用于版本间对比
3. **安全类问题汇总** — 安全接管/碰撞风险/闯红黄灯等，逐条列出（7列：车辆、行号、区域、现象描述、底色标记、trigger、jira），红色高亮框标注重点
4. **TOP问题** — 拆分为城区 Top 10 和高速 Top 10 两个独立表格，每表含排名+类型+条数+占比+典型场景，最后附总结段落
5. **各车详情** — 每车按城区/高速分表，表格列为「类别 | 条数 | 摘要 | trigger | jira」（5列），goodcase 类别标注 ✅

## 工作流程

### Step 0（强制前置步骤）：清理旧中间文件

**每次运行前，必须执行此步骤，清理 skill 目录下所有旧会话留下的中间文件，防止读旧数据。**

```bash
rm -f ~/.workbuddy/skills/road-test-summary/part*.xml
rm -f ~/.workbuddy/skills/road-test-summary/doc*.xml
rm -f ~/.workbuddy/skills/road-test-summary/stats_*.json
rm -f ~/.workbuddy/skills/road-test-summary/batch*.xml
```

### Step 1：获取 spreadsheet token 并验证 sheet 列表完整性

- wiki 链接：先用 `lark-cli wiki +node-get` 获取 `obj_token`（spreadsheet token）
- 电子表格链接：直接提取 token

**关键改进：必须先确认 sheet 列表完整性**
```bash
lark-cli sheets +workbook-info --spreadsheet-token "<token>" --as user
```
- 记录 workbook-info 返回的所有 sheet 名称
- 与用户明确指定要排除的 sheet（如"不要 XXX"）做差集
- 确认最终待处理列表完整后，再传入 process_stats
- **禁止凭记忆或猜测拼写 sheet 名称，必须以 workbook-info 返回的正式名称为准**

### Step 2：import 并调用 process_stats（飞书直读 + 统计）

**⚠️ 必须 import 使用，禁止自己生成脚本。** 直接 import 模块调用，脚本内部自动调用 lark-cli 读取所有数据。

```python
import sys, os
sys.path.insert(0, os.path.expanduser("~/.workbuddy/skills/road-test-summary"))
from scripts.process_data import process_stats

stats = process_stats(
    token="<spreadsheet_token>",
    sheets="0801-CA056,0801-CA073,0801-CA062,0801-CA075",
    regions="0801-CA056:1,0801-CA073:1,0801-CA062:1,0801-CA075:1",
)
```

如果已 `pip install -e ~/.workbuddy/skills/road-test-summary`，也可直接：
```python
from road_test_summary import process_stats, gen_document
```

也可以命令行运行（效果相同）：
```bash
python ~/.workbuddy/skills/road-test-summary/scripts/process_data.py --token "<token>" --sheets "0801-CA056,..." --regions "0801-CA056:1,..." --output stats_0801-CA056.json
```

**⚠️ 区域类型不能默认为城区。** 上面的 `--regions` 仅为示例，实际运行前 AI 必须根据每个 sheet 的路线描述判断区域类型，无法确定时必须询问用户。

**`--regions` 参数**（必填）：指定每个 sheet 的区域类型，格式 `sheet名:代码`，逗号分隔。
- `1` = 全部城区
- `2` = 全部高速
- `3` = 混合路段（脚本会暂停询问区间，AI 需转达用户确认）

**`--output` 参数**（必填）：指定 stats 输出文件路径，必须带车辆标识（如 `stats_0813-CA077.json`），禁止使用默认值 `stats_output.json`，防止多会话/多 sheet 互相覆盖。

**如何确定区域类型**：

脚本会自动检测 A列、B列 是否含区域标记关键词。外包填写不规范，标记可能在A列或B列：
- 某行 A列或B列含"城区""高速""高架""快速路"等 → 认定为标记行（即使C列有问题描述，该行既是标记行也是数据行）
- **C列不做区域检测**——问题描述中可能包含"城区路口右转"等文字，不是区域标记
- 标记行及其后数据行归属该区域，直到下一个标记行

区域归一化规则：
- "城区""城市""市区""快速路""快速" → 城区
- "高速""高架""高架路" → 高速
- 同时含"高架"和"快速路"（如"高架/快速路"）→ 高速

如果脚本自动检测到标记行，会直接使用，无需 `--regions` 参数。
如果未检测到标记行，AI 需根据路线描述和问题描述内容判断，**无法确定时必须询问用户，禁止默认为城区**。

脚本自动完成：
- 调用 `lark-cli sheets +workbook-info` 获取 sheet_id 和实际行数
- 并行调用 `lark-cli sheets +cells-get`（C列背景色 + 描述）和 `+csv-get`（A~M列数据）和 `+cells-get`（L~M列链接）
- 自动检测区域标记（仅扫描 A列/B列 是否含"城区""高速""高架""快速路"等关键词，快速路→城区，高架→高速；C列不做检测——问题描述中可能包含"城区路口右转"等文字，不是区域标记）
- 过滤空描述行、版本号行、路线名行
- 按 30 类关键词分类
- 标记 goodcase（柠檬绿底色 `#b3d600`）和 badcase（橙色底色 `#ff8800`）
- 输出 `stats_output.json`

**参数说明**：
- `--token`：飞书 spreadsheet token
- `--sheets`：要处理的 sheet 名称列表，逗号分隔
- `--output`：输出文件路径（默认 `stats_output.json`）
- `--start-row`：数据起始行（默认 18）

**区域标记缺失处理**：脚本会自动扫描 A列/B列 检测区域标记行（兼容外包不同写法；C列不做检测避免"城区路口右转"误判）。如果未检测到标记行，必须通过 `--regions` 参数指定每个 sheet 的区域类型。AI 读取数据后根据路线描述和问题描述内容判断，**无法确定时必须询问用户，禁止默认为城区**。

**运行后验证 sheet 完整性**：
process_stats 返回后，比对 `stats["sheet_stats"]` 与传入的 sheet 列表，确认无遗漏：
```python
requested = len(sheet_names)
processed = len(stats["sheet_stats"])
if requested != processed:
    processed_names = [s["name"] for s in stats["sheet_stats"]]
    skipped = [s for s in sheet_names if s not in processed_names]
    print(f"⚠️ 请求 {requested} 个 sheet，实际处理 {processed} 个，跳过 {len(skipped)} 个: {skipped}")
    # 对跳过的 sheet，AI 需主动询问用户区域类型，补传 --regions 参数后重新运行
```

**关键改进：区域检测失败的 sheet 由 AI 主动询问**
- 脚本中 `auto_detect_regions` 返回空/None 时会在汇总输出中列出被跳过的 sheet
- AI 在 Step 2 的输出中看到 `⚠️ 请求 X 个 sheet，实际处理 Y 个，跳过 Z 个` 的警告后，**必须主动询问用户**确定这些 sheet 的区域类型
- 询问格式："Sheet X 的路线是 'XX'，没有区域标记，请确认是 1)全部城区 2)全部高速 3)混合路段"
- 用户确认后，添加 `--regions` 参数重新运行

### Step 2.5：检查"其他"类条目并补分类（LLM 智能分类）

运行 `process_stats` 后，检查 stats 中的 `all_results`，找出 `category == "其他"` 的条目（排除 goodcase）。
对这些条目，AI 根据问题描述内容，从 30 类中选择最匹配的分类，直接修改 stats dict：

```python
# 找出"其他"类条目
others = [x for x in stats["all_results"] if x["category"] == "其他" and not x.get("is_goodcase")]
print(f"其他类: {len(others)}条")

# AI 逐条判断分类（根据 30 类定义和问题描述内容）
for item in others:
    desc = item["desc"]
    # AI 根据描述内容判断属于哪一类
    # 例如 "巡航经过右侧VRU触发前碰撞预警" → "碰撞风险/安全接管"
    new_cat = "碰撞风险/安全接管"  # AI 判断结果
    item["category"] = new_cat
    print(f"  {item['sheet']} Row{item['row']}: {desc[:30]} → {new_cat}")

# 如果修改了分类，需重新生成 top10 和 safety_items
# 可以直接传修改后的 stats 给 gen_document
```

**分类判断规则**：
- 优先匹配 30 类的语义含义，而非单纯关键词
- "碰撞""撞""风险""预警""AEB/FCW""鬼探头""刹停过晚" → 碰撞风险/安全接管
- "减速""降速""急刹""体感差""刹车过重" → 异常减速
- "不提速""不敢提速""速度慢""效率低""通行慢""红圈限速" → 不达限速/效率偏慢
- "不走""停滞""刹停不走""卡住""效率接管" → 停滞不前/停车不走
- "顿挫""抖动""跳动""晃""来回" → 点刹/顿挫
- "划船" → 纵向划船
- "退出功能""拨杆""异常退出""导航自动退出" → 拨杆不退功能
- "轨迹不合理""转弯幅度" → 转弯幅度异常
- "礼让""避让过度""防御强""礼让过度""尬停" → 博弈尬停
- "选道""效率变道""导航变道时机晚""路口选道""车道选取不合理" → 选道/变道决策
- "导航变道""变道触发晚" → 选道/变道决策
- "重刹" → 重刹
- "压实线""实线变道""压线""压导流渠" → 压实线/实线变道
- "内切""外切""偏左""偏右""骑线" → 不居中/骑线
- "多余变道""变道晚""变道过程慢" → 多余变道/变道晚
- "不绕行""跟慢车""不变道" → 不绕行/跟慢车不变道
- "绕行晚""绕行犹豫""绕行不合理" → 绕行问题
- "向右打""向左打""方向盘抽搐""打方向" → 方向盘角度异常
- "多余摆动""反打" → 方向盘多余摆动
- "无法接管""抢方向盘" → 方向盘无法接管
- "转向灯""未打灯""打灯迟" → 转向灯不合理
- "变道退回""退回" → 变道退回
- "偏航" → 偏航
- "跟车距离""跟车远""跟车过近""跟停较远" → 跟车距离远
- "hmi""限速异常""车机显示""动画显示" → HMI显示异常
- "降级""漫游""模式切换""隧道降级" → 降级/模式切换
- "猛加速""急加速""起步猛加速""加速过猛""窜车" → 急加速/猛加速
- "越线停车""越过停止线""停过停止线""停车越线""停车位置靠前/靠后" → 停车位置异常
- 无法判断的保留"其他"

**补分类后必须同步 stats**：Step 2.5 修改 `all_results` 中分类后，必须重新生成 `stats['safety_items']`：
```python
SAFETY_CATS = {'碰撞风险/安全接管', '闯红黄灯'}
stats['safety_items'] = [x for x in stats['all_results'] if x['category'] in SAFETY_CATS and not x.get('is_goodcase')]
```
否则 `gen_document` 用的派生 safety 列表与 `stats['safety_items']` 快照会不一致，导致回读检查 ERROR。

**补分类后必须清理 secondary_categories**：
修改 `item["category"]` 后，`item["secondary_categories"]` 可能仍包含新主类别本身，导致摘要尾部"也涉及：XXX"重复显示主类别。
调用 `process_data.fix_secondary_categories(stats)` 清理：
```python
from scripts.process_data import fix_secondary_categories
stats = fix_secondary_categories(stats)
```

**补分类后**：AI 应将本次新增的关键词模式告知用户（如"建议在 keyword_rules.py 的XX类加入'撞路沿'关键词"），由用户决定是否更新 skill。AI 不应自行修改 keyword_rules.py。

**⚠️ 必须 import 使用，禁止自己生成 XML。**

```python
from scripts.gen_doc import gen_document

result = gen_document(stats=stats)  # output_prefix 已自动从数据推导，不需手动传
if result["passed"]:
    part1 = result["parts"]["part1"]  # 总览
    part2 = result["parts"]["part2"]  # 安全类
    part3 = result["parts"]["part3"]  # TOP问题
    part4 = result["parts"]["part4a"]  # 各车详情
else:
    print("自检未通过，停止")
```

**⚠️ 生成 XML 后的校验（必须执行）：**
1. 确认 `part4_detail.xml` 的标题包含目标车辆名
2. 控制台会输出 `📁 输出文件前缀: XXX`，根据这个前缀找到对应的 `{前缀}_part4_detail.xml`
3. 用 `head -1 {前缀}_part4_detail.xml` 查看，确认内容为 `<h2>目标车辆（...）— N条</h2>`
4. 如果标题是其他车辆，说明 stats 数据不正确，必须回 Step 2 排查

也可以命令行运行（效果相同）：
```bash
python ~/.workbuddy/skills/road-test-summary/scripts/gen_doc.py --stats stats_0801-CA056.json --output-prefix 0801-CA056
```

脚本自动完成：
- 合并链接 URL、显示文本、真实背景色到每条记录
- 生成 4 个 XML 文件：{prefix}_part1_overview.xml、{prefix}_part2_safety.xml、{prefix}_part3_top.xml、{prefix}_part4_detail.xml（prefix 由 `--output-prefix` 或 `output_prefix` 参数指定）
- 执行 19 项自检（S1~S6 结构 + C1~C13 内容，含 TOP 表 trigger/jira 链接检查）
- 自检全 PASS → 准备写入飞书文档；任何 FAIL → 停止输出

**参数说明**：
- `--stats`：统计数据文件（Step 2 输出）
- `--output-prefix`：输出 XML 文件名前缀，必须带车辆标识（如 `0813-CA077`），禁止为空，防止多会话覆盖
- `--links`：链接配置文件（飞书直读模式下已包含在 stats 中，可传空文件）
- `--cells`：单元格文本文件（同上）
- `--bg`：背景色文件（同上）

### Step 4：创建飞书文档并写入 XML

用 `lark-cli docs +create` 创建空文档，然后分 3 步用 `+update --command append` 写入：
1. 第一次 append：Part1（总览）+ Part2（安全类）拼接后一次写入
2. 第二次 append：Part3（TOP 问题）
3. 第三次 append：Part4（各车详情）

**文档结构：**

```
一、总览
  各车汇总表：车辆、测试路线、总数、城区、高速、主要问题类型
  合计行

Goodcase 场景汇总
  goodcase 逐条明细表（车辆、行号、区域、表现描述、trigger、jira）← 6列
  trigger/jira 列为超链接，有jira的行只贴jira列、trigger列留空

二、安全类问题汇总
  安全类逐条明细表（车辆、行号、区域、现象描述、底色标记、trigger、jira）← 7列
  trigger/jira 列为超链接，有jira的行只贴jira列、trigger列留空
  红色高亮框标注重点，被橙色底色标记的行需额外标注「‼️底色标记重点」

三、TOP问题
  城区 Top 10 表：排名、类型、条数、占比、典型场景、trigger、jira ← 7列
  高速 Top 10 表：排名、类型、条数、占比、典型场景、trigger、jira ← 7列
  总结段落（城区/高速前3类占比说明）

四、各车详情
  每车一个 h2：标题格式 "车号（路线）— N条（城区X，高速Y）"
  每车下面按城区/高速各一个 h3
  每个 h3 下是一张表：类别 | 条数 | 摘要 | trigger | jira ← 5列
  trigger/jira 列为超链接，有jira的行只贴jira列、trigger列留空
  **trigger/jira 列贴所有 case 的链接**（不再限制 badcase）
  TOP 表中 trigger/jira 列仅贴 badcase 的链接
  同类多个链接用 <br/> 分行
  摘要列有内容，概括该类问题的典型场景
```

**文档格式规则**：使用 XML 格式，表格用 `<table>` 标签，表头用 `<th background-color="light-gray">`，高亮框用 `<callout emoji="🔴" background-color="light-red" border-color="red">`。

**表格列宽规则**：所有表格必须在 `<table>` 标签后紧跟 `<colgroup>` 定义列宽(px)。

| 表格 | 列 | 列宽(px) |
|------|-----|---------|
| 总览表 | 车辆\|测试路线\|总数\|城区\|高速\|主要问题类型 | 120\|150\|60\|60\|60\|200 |
| Goodcase汇总表 | 车辆\|行号\|区域\|表现描述\|trigger\|jira | 120\|60\|60\|300\|200\|120 |
| 安全类表 | 车辆\|行号\|区域\|现象描述\|底色标记\|trigger\|jira | 100\|60\|60\|300\|100\|150\|120 |
| TOP表 | 排名\|类型\|条数\|占比\|典型场景\|trigger\|jira | 50\|150\|50\|60\|200\|200\|120 |
| 各车详情表 | 类别\|条数\|摘要\|trigger\|jira | 150\|50\|300\|200\|120 |

**超长内容处理**：XML 内容较长时写入本地文件，用 `@filename` 相对路径传入，避免命令行转义问题。

**链接编码规则**：飞书文档 XML 中 `<a href="...">` 的 URL 内双引号必须用 `&#34;` 编码。

**链接显示名规则**：trigger/jira 的显示文本必须从数据中获取（如 `CA079_20260731-105744-389`、`MONO-184961`），**禁止使用 "trigger" 或 "jira" 等通用词作为显示名**。

**底色标记处理**：
- 橙色（`#ff8800`）→ badcase，需研发解决，在安全类汇总和详情表中标注底色标记列
- 柠檬绿（`#b3d600`）→ goodcase，标记 `is_goodcase=True` 并计入统计，在文档中单独汇总
- 无底色或白色背景 → 普通 problem case，正常统计

**更新已有文档时**：如果用 `overwrite` 替换部分内容后发现残留孤儿 block，需要逐个用 `block_delete` 清理。

### Step 5：发送飞书消息通知

```bash
lark-cli im +messages-send --as bot --user-id "<open_id>" --text "文档已生成：<url>"
```

### Step 6：文档自检与修正（自动回读检查，必须执行）

**⚠️ 必须执行此步骤，不能跳过。**

文档写入完成后，AI 调用 `run_post_write_check` 自动回读飞书实际渲染内容进行验证，发现问题直接修正：

1. **导入回读检查函数**：
```python
from references.self_check import run_post_write_check
```

2. **调用回读检查**（紧接 Step 4 写入文档之后，Step 5 发送消息之前）：
```python
# 用 lark-cli 获取 doc_token（从 docs +create 的返回结果中提取）
doc_token = "HC83dkWO6..."  # 替换为实际的文档 token

# 执行回读检查
issues = run_post_write_check(doc_token, data)

# 如果有 ERROR 级别问题，直接修正
if issues:
    errors = [x for x in issues if x['level'] == 'ERROR']
    if errors:
        print(f"发现 {len(errors)} 个 ERROR 问题，开始修正...")
        for issue in errors:
            # 根据 issue['detail'] 判断问题类型，用 block_replace/block_delete+block_insert 修正
            print(f"  修正: {issue['detail']}")
        # 修正后重新 fetch 确认
        issues_after = run_post_write_check(doc_token, data)
        if not [x for x in issues_after if x['level'] == 'ERROR']:
            print("修正后全部通过")
```

**注意**：`run_post_write_check` 内部通过子进程调用 `lark-cli`，如果 `lark-cli` 不在 PATH 中，子进程会找不到。如遇到 `[WARN] +fetch 异常: [WinError 2] 系统找不到指定的文件`，说明 lark-cli 不在子进程的 PATH 中，建议用 `lark-cli docs +fetch` 手动验证回读。

3. **回读检查自动完成以下项目**：
   - 四个章节标题是否存在（一、总览 / 二、安全类问题汇总 / 三、TOP问题 / 四、各车详情）
   - 总览合计条数是否与数据一致
   - 安全类 callout 标注的条数是否正确
   - badcase 底色标记是否标注了"底色标记重点"
   - goodcase 汇总表是否存在（如有 goodcase）
   - 文档中是否有超链接

4. **如发现问题，直接修正**：
   - 修正方式：用 `lark-cli docs +update --command block_replace` 替换有问题的 block
   - 或重新生成有问题的 XML 部分，用 `block_delete` 删旧内容 + `block_insert` 插入新内容
   - 修正后重新 `+fetch` 确认

5. **修正完成后向用户报告**：列出发现的问题和修正内容（如"其他类3条已补分类为异常减速2条+碰撞风险1条，已更新文档"）

6. **关键词沉淀**：如果 Step 2.5 中 AI 补分类了新写法（如"撞路沿""碰撞预警"等关键词匹配不到的描述），在报告末尾汇总建议新增的关键词：
   - 格式："建议在 keyword_rules.py 中新增关键词：碰撞风险/安全接管 += ['撞路沿', '碰撞预警', '前碰撞预警']；异常减速 += ['急刹', '体感差']"
   - 由用户决定是否更新 skill，AI 不应自行修改 keyword_rules.py

## 排除规则

- **goodcase 不排除，标记后计入统计**：柠檬绿底色（`#b3d600`）的行标记为 `is_goodcase=True`，正常计入统计并在文档中单独汇总。TOP 10 问题排名排除 goodcase。
- **非问题描述行排除**：描述含版本号特征（`saturnV_all`、`_alpha_`、`SWD`、`SafetyRel_Full`）或无时间戳且为短文本路线名
- **空描述行排除**：C 列为空或纯空白的行不计入统计
- **背景色标记识别**：橙色（`#ff8800`）= badcase，柠檬绿（`#b3d600`）= goodcase

## 问题分类（30 类）

根据现象描述文本，按关键词匹配分类（优先级从高到低，多标签匹配：第一个命中为主类别，后续为次要标签）。
特殊规则：描述含"效率接管"时不归入"碰撞风险/安全接管"类（但"非效率接管"仍可归入碰撞类）。

**编号说明**：优先级 1-17、19-30、99=其他。优先级 18 历史上预留，现已废弃，禁止使用。

| 优先级 | 分类 | 匹配关键词 |
|--------|------|-----------|
| 1 | 碰撞风险/安全接管 | 安全接管、碰撞风险、碰撞预警、未识别障碍物、鬼探头、刹停过晚、冲撞、撞路沿、撞护栏、危险变道、恐慌、AEB、aeb、FCW、fcw、前碰撞预警 |
| 2 | 闯红黄灯 | 闯红灯、闯黄灯 |
| 3 | 重刹 | 重刹 |
| 4 | 点刹/顿挫 | 点刹、顿挫、不平顺、不平缓、刹停不稳、溜车、溜停、停顿、抖动、跳动、来回、晃 |
| 5 | 异常减速 | 异常减速、减速较多、减速体感、防御性减速、过度防御、减速较早、减速偏重、差异减速、持续减速、提前减速、减速到、多余减速、一直减速、降速、异常降速、多余降速、降速较多、持续降速、提前降速、速降、减速多、减速过多、防御过强、减速急、刹车急、刹车重、刹车晚、刹车过重、收油门、上坡减速、上坡降速、绿灯减速、绿灯过路口减速、异常加减速、急刹、体感差、体感不适 |
| 6 | 纵向划船 | 划船 |
| 7 | 不居中/骑线 | 不居中、骑线、骑虚线、骑中间虚线、骑右侧虚线、偏左、偏右、右偏、左偏、内切、外切、贴线、贴心、贴左、贴边、长时间骑线、贴边行驶 |
| 8 | 压实线/实线变道 | 压实线、实线变道、实线、压非机动车道、压导流线、压线、压黄实线、导流区、压导流渠 |
| 9 | 画龙 | 画龙 |
| 10 | 多余变道/变道晚 | 多余变道、变道晚、合流车道变道、变道过慢、变道过程过慢、变道过程缓慢、变道过程慢、变道慢 |
| 11 | 转弯幅度异常 | 转弯幅度、转大弯、转小弯、压curb、转弯半径、转弯慢 |
| 12 | 方向盘角度异常 | 打多了、向右打、向左打、打方向、方向盘抽搐、多余向右打、甩方向、往右打、往左打、右打、左打、方向多余 |
| 13 | 方向盘多余摆动 | 多余摆动、反打、摆动过大 |
| 14 | 拨杆不退功能 | 不退功能、未退功能、退出功能、自动退出功能、异常退出、导航自动退出、导航自动异常退出 |
| 15 | 方向盘无法接管 | 无法接管、接管不了、抢方向盘、方向盘接管不了 |
| 16 | 不绕行/跟慢车不变道 | 不绕行、不变道、跟慢车、跟行低速、不找机会变、不效率变道、不变道保守、跟低速、不绕行保守、窄路会车犹豫、会车犹豫、窄路会车 |
| 17 | 绕行问题 | 绕行晚、绕行犹豫、绕行时机、绕行不足、绕行不合理、绕行、绕行右侧、绕行慢 |
| 19 | 不达限速/效率偏慢 | 不达限速、不达max、max、车速太低、车速较低、不提速、不敢提速、不加速、提速慢、提速困难、车速始终、速度过慢、速度慢、车速低、速度15、速度8、速度5-7、速度3-4、速度7-8、速度8-9、小路速度、速跑、效率偏慢、效率低、效率过慢、通行缓慢、低速蠕行、转弯缓慢、缓慢、速度较慢、右转慢、左转慢、起步慢、起步/提速慢、提速较慢、红圈限速、红圈50、红圈60、红圈80、红圈90、红圈30、红圈40、红圈120、时速过慢、时速20、通行过慢、通行效率过低、速度较低、车速较低、进功能后提速慢、过程慢、过程过慢、通行慢、通行较慢 |
| 20 | 停滞不前/停车不走 | 停滞不前、停止不前、停车不走、刹停不走、异常不走、不走、不敢走、刹停不敢走、不起步、异常刹停、刹停、停止线绑错、停止线错误绑定、异常停滞、减速停滞、效率接管、卡住不动 |
| 21 | 转向灯不合理 | 转向灯、打左转灯、变道未打灯、未打灯、打灯迟、乱打、先变道再打灯、打灯、先打灯、后打灯 |
| 22 | 变道退回 | 变道退回、退回、变道取消 |
| 23 | 偏航 | 偏航、未驶入正确道路 |
| 24 | 选道/变道决策 | 选道错误、选道犹豫、变道犹豫、变道保守、选错车道、驶错车道、未选择效率车道、选择车道犹豫、效率车道、选道效率、导航变道时机晚、变道触发晚、变道触发过晚、路口选道、选道不及时、车道选取不合理 |
| 25 | 跟车距离远 | 跟车距离、跟车远、跟车过近、跟车距离不稳定、跟停距离、跟车刹车、跟车刹车急、跟车刹车略急、跟停较远 |
| 26 | 博弈尬停 | 博弈尬停、不合理礼让、避让过度、过度避让、过度礼让、超让、未礼让、避让不合理、防御强、礼让过度、一直礼让、犹豫减速、尬停、窄路通行尬停 |
| 27 | HMI显示异常 | hmi、限速异常、车机显示绿灯、车机显示红灯、动画显示右转、动画显示左转、车机动画、显示与实际不符 |
| 28 | 降级/模式切换 | 降级为漫游、异常降级、模式切换、降级成漫游、隧道降级 |
| 29 | 急加速/猛加速 | 猛加速、急加速、起步猛加速、加速过猛、窜车、窜动、加速过急、加速急 |
| 30 | 停车位置异常 | 越线停车、越过停止线、停过停止线、停车越线、停车位置靠前、停车位置靠后、未停在停止线内、停车位置不合理、停车位置不佳 |
| 99 | 其他 | 未匹配以上任何类别 |

压实线/实线变道场景细化：摘要中区分路口变道压实线、路口前压线、路口后压线、压导流线、压黄实线、实线变道。

## 注意事项

- 文档操作使用 `--as user` 身份
- 发送消息使用 `--as bot --user-id <open_id>`
- 用户 open_id: 通过 `lark-cli auth status` 获取当前用户 open_id
- **区域类型禁止默认为城区。AI 必须根据每个 sheet 的路线描述（A列）和问题描述内容判断区域类型，无法确定时必须询问用户确认。通过 `--regions` 参数传入。**
- **列宽说明**：飞书文档 API 会丢弃 colgroup 中的 width 属性，创建文档后需提示用户手动调整列宽

## 并行会话安全（重要）

**同一个 skill 目录下，禁止两个会话同时运行。** 所有中间文件（`stats_*.json`、`part*.xml`、`doc*.xml`、`batch*.xml`）均为固定相对路径，并行会话会互相覆盖，导致数据错乱。

强制规范：
- 每次运行前必须执行 **Step 0** 清理旧中间文件
- 所有中间文件自动带车辆/会话标识命名（前缀由数据自动推导），无需手动传参
- 生成 XML 后必须校验 part4 标题是否包含正确的目标车辆名
- 生成文档后执行回读检查，验证各车详情章节标题
