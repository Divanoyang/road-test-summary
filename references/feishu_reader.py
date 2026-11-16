# -*- coding: utf-8 -*-
"""飞书电子表格数据读取模块 — 封装 lark-cli 调用逻辑。

提供 read_spreadsheet() 函数，接收 spreadsheet_token 和 sheet 名称列表，
返回与 process_data.py 的 JSON 输入格式相同的数据结构。

用法:
    from references.feishu_reader import read_spreadsheet
    data = read_spreadsheet(token, ["0801-CA056", "0801-CA073"], default_start_row=18)
    # data = {"date": "...", "vehicles": [...]}

设计原则:
- subprocess 用列表传参，不用 shell=True（避免中文/空格路径问题）
- sheet 间 API 调用用 ThreadPoolExecutor 并行（≤8 并发）
- 先读 workbook-info 获取实际行数，动态设置 range（防数据截断）
"""
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

# 查找 lark-cli 路径
def _find_lark_cli():
    """查找 lark-cli 可执行文件路径。

    查找顺序：LARK_CLI 环境变量 → PATH → WorkBuddy 连接器包 → 旧版路径。
    WorkBuddy 内置位置：~/.workbuddy/binaries/node/cli-connector-packages/
    """
    from shutil import which
    env_path = os.environ.get("LARK_CLI", "")
    if env_path and os.path.exists(env_path):
        return env_path
    path = which("lark-cli")
    if path:
        return path
    home = os.path.expanduser("~")
    connector_dir = os.path.join(home, ".workbuddy", "binaries", "node", "cli-connector-packages")
    candidates = [
        os.path.join(connector_dir, "lark-cli.cmd"),  # Windows shim
        os.path.join(connector_dir, "lark-cli"),      # bash shim
        os.path.join(home, ".workbuddy", "bin", "lark-cli"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "lark-cli", "lark-cli.exe"),
    ]
    for p in candidates:
        if p and os.path.exists(p):
            return p
    raise FileNotFoundError("lark-cli not found. Please install lark-cli and add to PATH, or set LARK_CLI to its full path.")


def _run_lark_cli(args, timeout=30, max_retries=3):
    """运行 lark-cli 命令，返回解析后的 JSON 数据。
    失败时按指数退避重试（最多 max_retries 次）。

    args: lark-cli 参数列表（不含 lark-cli 本身）
    返回: dict (JSON 解析结果)
    """
    lark_path = _find_lark_cli()
    cmd = [lark_path] + args
    last_err = None
    for attempt in range(max_retries):
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, encoding="utf-8")
            if result.returncode != 0:
                last_err = RuntimeError(f"lark-cli failed: {result.stderr[:200]}")
                if attempt < max_retries - 1:
                    wait = 2 ** attempt  # 1s, 2s, 4s
                    print(f"  [WARN] lark-cli 调用失败（{attempt+1}/{max_retries}），{wait}s 后重试...")
                    time.sleep(wait)
                    continue
                raise last_err
            output = result.stdout.strip()
            if not output:
                raise RuntimeError(f"lark-cli returned empty output for: {' '.join(args[:3])}")
            try:
                return json.loads(output)
            except json.JSONDecodeError:
                raise RuntimeError(f"lark-cli output not JSON: {output[:200]}")
        except subprocess.TimeoutExpired as e:
            last_err = e
            if attempt < max_retries - 1:
                wait = 2 ** attempt
                print(f"  [WARN] lark-cli 超时（{attempt+1}/{max_retries}），{wait}s 后重试...")
                time.sleep(wait)
                continue
            raise
    if last_err:
        raise last_err


def _get_sheet_ids(token, sheet_names):
    """获取 spreadsheet 中所有 sheet 的 id 和名称映射。

    返回: (name_to_id dict, sheets_data list)
    """
    resp = _run_lark_cli([
        "sheets", "+workbook-info",
        "--spreadsheet-token", token,
        "--as", "user",
        "--format", "json",
    ])
    if not resp.get("ok"):
        raise RuntimeError(f"Failed to get workbook info: {resp.get('error', {})}")

    sheets = resp.get("data", {}).get("sheets", [])
    name_to_id = {}
    for s in sheets:
        # 字段名兼容：sheet_name（新）或 title（旧）
        name = s.get("sheet_name", s.get("title", ""))
        name_to_id[name] = s["sheet_id"]

    # 验证用户指定的 sheet 都存在
    result = {}
    for name in sheet_names:
        if name not in name_to_id:
            print(f"⚠️ Sheet '{name}' not found in spreadsheet. Available: {list(name_to_id.keys())}")
            continue
        result[name] = name_to_id[name]
    return result, sheets


def _get_sheet_row_count(token, sheet_id, sheets_data=None):
    """获取 sheet 的实际行数。默认 500（而非 105），防止大表截断。"""
    DEFAULT_ROW_COUNT = 500
    if sheets_data:
        # 复用已有的 workbook-info 数据
        for s in sheets_data:
            if s["sheet_id"] == sheet_id:
                rc = s.get("row_count", DEFAULT_ROW_COUNT)
                if rc == DEFAULT_ROW_COUNT:
                    print(f"  [WARN] sheet_id={sheet_id} 行数未在 workbook-info 中，使用默认 {DEFAULT_ROW_COUNT}")
                return rc
        return DEFAULT_ROW_COUNT
    resp = _run_lark_cli([
        "sheets", "+workbook-info",
        "--spreadsheet-token", token,
        "--as", "user",
        "--format", "json",
    ])
    sheets = resp.get("data", {}).get("sheets", [])
    for s in sheets:
        if s["sheet_id"] == sheet_id:
            return s.get("row_count", DEFAULT_ROW_COUNT)
    return DEFAULT_ROW_COUNT


def _read_c_column(token, sheet_id, start_row, end_row):
    """读取 C 列：背景色 + 描述文本。

    返回: {row_num: {"desc": str, "bg_color": str}}
    """
    range_str = f"C{start_row}:C{end_row}"
    resp = _run_lark_cli([
        "sheets", "+cells-get",
        "--spreadsheet-token", token,
        "--sheet-id", sheet_id,
        "--as", "user",
        "--range", range_str,
        "--format", "json",
    ], timeout=60)

    result = {}
    cells = resp.get("data", {}).get("ranges", [])
    if not cells:
        return result

    # cells-get 返回 ranges[].cells[][]
    for range_data in cells:
        rows = range_data.get("cells", [])
        for row_idx, row_cells in enumerate(rows):
            row_num = start_row + row_idx
            cell = row_cells[0] if row_cells else {}
            desc = cell.get("value", "") or ""
            bg_color = cell.get("cell_styles", {}).get("background_color", "") or ""
            result[row_num] = {"desc": desc, "bg_color": bg_color}

    return result


def _read_a_to_m_columns(token, sheet_id, start_row, end_row):
    """读取 A~M 列：区域标记(A)、时间(B)、描述(C)、trigger链接(L)、jira链接(M)。

    返回: {row_num: {"time": str, "desc": str, "trigger": str, "jira": str, "region_marker": str}}
    """
    range_str = f"A{start_row}:M{end_row}"
    resp = _run_lark_cli([
        "sheets", "+csv-get",
        "--spreadsheet-token", token,
        "--sheet-id", sheet_id,
        "--as", "user",
        "--range", range_str,
    ], timeout=60)

    # csv-get 返回 annotated_csv 格式：[row=N] field1,field2,...
    annotated_csv = resp.get("data", {}).get("annotated_csv", "")
    if not annotated_csv:
        # 兼容旧格式
        annotated_csv = resp.get("data", {}).get("content", "")
    if not annotated_csv:
        annotated_csv = resp.get("data", {}).get("csv", "")

    result = {}
    if not annotated_csv:
        return result

    # 解析 annotated_csv：每行格式 [row=N] field1,field2,...
    import re
    line_pattern = re.compile(r'^\[row=(\d+)\]\s*(.*)$')
    for raw_line in annotated_csv.strip().split("\n"):
        m = line_pattern.match(raw_line.strip())
        if not m:
            continue
        row_num = int(m.group(1))
        csv_content = m.group(2)
        # CSV 解析
        fields = _parse_csv_line(csv_content)
        if len(fields) < 13:
            # 列数不足，填充空值
            fields.extend([""] * (13 - len(fields)))
        # A=0(区域标记), B=1(时间), C=2(描述), L=11(trigger), M=12(jira)
        region_marker = fields[0] if len(fields) > 0 else ""
        time_str = fields[1] if len(fields) > 1 else ""
        desc = fields[2] if len(fields) > 2 else ""
        trigger = fields[11] if len(fields) > 11 else ""
        jira = fields[12] if len(fields) > 12 else ""
        result[row_num] = {"time": time_str, "desc": desc, "trigger": trigger, "jira": jira, "region_marker": region_marker}

    return result


def _parse_csv_line(line):
    """简单 CSV 行解析（处理引号包裹的字段）。"""
    import csv
    try:
        reader = csv.reader([line])
        return next(reader)
    except Exception:
        return line.split(",")


def _read_lm_columns(token, sheet_id, start_row, end_row):
    """读取 L~M 列：trigger/jira 的超链接 URL 和显示文本。

    返回: {row_num: {"trigger_url": str, "trigger_text": str, "jira_url": str, "jira_text": str}}
    """
    range_str = f"L{start_row}:M{end_row}"
    resp = _run_lark_cli([
        "sheets", "+cells-get",
        "--spreadsheet-token", token,
        "--sheet-id", sheet_id,
        "--as", "user",
        "--range", range_str,
        "--format", "json",
    ], timeout=60)

    result = {}
    cells = resp.get("data", {}).get("ranges", [])
    if not cells:
        return result

    for range_data in cells:
        rows = range_data.get("cells", [])
        for row_idx, row_cells in enumerate(rows):
            row_num = start_row + row_idx
            trigger_cell = row_cells[0] if len(row_cells) > 0 else {}
            jira_cell = row_cells[1] if len(row_cells) > 1 else {}

            trigger_url = ""
            trigger_text = trigger_cell.get("value", "") or ""
            # 从 rich_text 提取链接
            rich_text = trigger_cell.get("rich_text", [])
            for rt in rich_text:
                if rt.get("link"):
                    trigger_url = rt["link"]
                    break

            jira_url = ""
            jira_text = jira_cell.get("value", "") or ""
            rich_text_jira = jira_cell.get("rich_text", [])
            for rt in rich_text_jira:
                if rt.get("link"):
                    jira_url = rt["link"]
                    break

            result[row_num] = {
                "trigger_url": trigger_url,
                "trigger_text": trigger_text,
                "jira_url": jira_url,
                "jira_text": jira_text,
            }

    return result


def _read_single_sheet(token, sheet_name, sheet_id, start_row=18, sheets_data=None):
    """读取单个 sheet 的所有数据（C列 + A~M列 + L~M列）。

    返回: {"name": str, "records": [...]}
    """
    # 1. 获取实际行数
    row_count = _get_sheet_row_count(token, sheet_id, sheets_data)
    if row_count <= start_row:
        print(f"  ⚠️ {sheet_name}: 行数 {row_count} <= 起始行 {start_row}，返回空")
        return {"name": sheet_name, "records": []}
    end_row = max(row_count, start_row + 80)  # 至少读 80 行
    print(f"  📖 {sheet_name}: 行数 {row_count}, 读取范围 {start_row}-{end_row}")

    # 2. 并行读取 3 批数据（C列 / A~M列 / L~M列）
    with ThreadPoolExecutor(max_workers=3) as executor:
        fut_c = executor.submit(_read_c_column, token, sheet_id, start_row, end_row)
        fut_am = executor.submit(_read_a_to_m_columns, token, sheet_id, start_row, end_row)
        fut_lm = executor.submit(_read_lm_columns, token, sheet_id, start_row, end_row)
        c_data = fut_c.result()
        am_data = fut_am.result()
        lm_data = fut_lm.result()

    # C 列数据为空告警（可能是 cells-get 失败 / 限流）
    if not c_data:
        print(f"  ⚠️ {sheet_name}: C 列背景色读取为空，bg_color/is_goodcase/is_badcase 可能不准")

    # 3. 合并数据
    records = []
    all_rows = sorted(set(c_data.keys()) | set(am_data.keys()) | set(lm_data.keys()))
    for row_num in all_rows:
        c = c_data.get(row_num, {})
        am = am_data.get(row_num, {})
        lm = lm_data.get(row_num, {})

        # C 列描述优先用 cells-get 的值
        desc = c.get("desc", "") or am.get("desc", "")
        bg_color = c.get("bg_color", "")

        # trigger/jira 显示文本和 URL
        trigger_text = lm.get("trigger_text", "") or am.get("trigger", "")
        jira_text = lm.get("jira_text", "") or am.get("jira", "")
        trigger_url = lm.get("trigger_url", "")
        jira_url = lm.get("jira_url", "")

        records.append({
            "row": row_num,
            "time": am.get("time", ""),
            "desc": desc,
            "trigger": trigger_text,
            "jira": jira_text,
            "trigger_url": trigger_url,
            "jira_url": jira_url,
            "bg_color": bg_color,
            "region_marker": am.get("region_marker", ""),
        })

    print(f"  ✅ {sheet_name}: 读取 {len(records)} 条记录")
    return {"name": sheet_name, "records": records}


def read_spreadsheet(token, sheet_names, start_row=18, max_workers=8):
    """从飞书电子表格读取所有 sheet 的数据。

    token: 飞书 spreadsheet token
    sheet_names: 要读取的 sheet 名称列表
    start_row: 数据起始行（默认 18）
    max_workers: 并行读取的最大 sheet 数（默认 8，防 API 限流）

    返回: 与 process_data.py JSON 输入格式相同的数据结构
    {
        "date": "",  # 日期从 sheet 名提取或留空
        "vehicles": [
            {"name": "0801-CA056", "route": "", "records": [...]},
            ...
        ]
    }
    """
    print(f"🔗 连接飞书表格: {token[:10]}...")
    print(f"📋 读取 {len(sheet_names)} 个 sheet: {sheet_names}")

    # 1. 获取 sheet_id 映射（同时获取行数信息）
    name_to_id, sheets_data = _get_sheet_ids(token, sheet_names)
    if not name_to_id:
        raise RuntimeError("没有找到任何匹配的 sheet")

    print(f"✅ 找到 {len(name_to_id)} 个 sheet")

    # 2. 并行读取所有 sheet 的数据
    vehicles = []
    sheet_count = len(name_to_id)

    if sheet_count <= max_workers:
        # 全部并行
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {
                executor.submit(_read_single_sheet, token, name, sid, start_row, sheets_data): name
                for name, sid in name_to_id.items()
            }
            for future in as_completed(futures):
                sheet_name = futures[future]
                try:
                    result = future.result()
                    vehicles.append(result)
                except Exception as e:
                    print(f"  ❌ {sheet_name} 读取失败: {e}")
    else:
        # 分批并行
        names = list(name_to_id.items())
        for i in range(0, len(names), max_workers):
            batch = names[i:i + max_workers]
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures = {
                    executor.submit(_read_single_sheet, token, name, sid, start_row, sheets_data): name
                    for name, sid in batch
                }
                for future in as_completed(futures):
                    sheet_name = futures[future]
                    try:
                        result = future.result()
                        vehicles.append(result)
                    except Exception as e:
                        print(f"  ❌ {sheet_name} 读取失败: {e}")

    # 按 sheet_names 顺序排序
    name_order = {name: i for i, name in enumerate(sheet_names)}
    vehicles.sort(key=lambda v: name_order.get(v["name"], 999))

    # 从 sheet 名提取日期（如 0801-CA056 → 0801）
    date = ""
    if vehicles:
        first_name = vehicles[0]["name"]
        if "-" in first_name:
            date = first_name.split("-")[0]

    # 从每个 vehicle 的 records 中提取路线名（A列第一个非空值）
    for v in vehicles:
        route = ""
        for r in v.get("records", []):
            marker = r.get("region_marker", "")
            if marker and marker.strip():
                route = marker.strip()
                break
        v["route"] = route

    print(f"\n📊 读取完成: {len(vehicles)} 个 sheet, {sum(len(v['records']) for v in vehicles)} 条记录")

    return {
        "date": date,
        "vehicles": vehicles,
    }
