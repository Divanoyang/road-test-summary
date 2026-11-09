# -*- coding: utf-8 -*-
"""
路测跟车记录数据统计模块

用法（安装后）：
    from road_test_summary import process_stats, gen_document

    # 飞书直读模式
    stats = process_stats(token="<spreadsheet_token>", sheets="0801-CA056,0801-CA073", regions="0801-CA056:1,0801-CA073:1")

    # 生成文档 XML
    result = gen_document(stats=stats)

命令行模式（兼容）：
    python process_data.py --token <token> --sheets "sheet1,sheet2" --regions "sheet1:1,sheet2:2" --output stats_output.json
    python gen_doc.py --stats stats_output.json
"""
import json
import os
import sys
from collections import defaultdict

# Import shared modules from references directory
_SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SKILL_DIR not in sys.path:
    sys.path.insert(0, _SKILL_DIR)
from references.console_utils import ensure_utf8_stdio
from references.keyword_rules import classify, is_goodcase, is_badcase_bg, is_non_description, KEYWORD_RULES, SAFETY_CATEGORIES
from references.region_detect import auto_detect_regions, get_region, prompt_user_for_region
from references.line_crossing_summary import gen_summary, gen_yaline_summary
from references.bg_color_override import override_bg_colors
from references.stats_utils import count_by_category, index_by_sheet_region


# ============================================================
# 参数解析
# ============================================================
def parse_args():
    args = {
        "token": "",
        "sheets": "",
        "input": "",
        "output": "stats_output.json",
        "bg": "",
        "start_row": 18,
        "regions": "",
    }
    i = 1
    while i < len(sys.argv):
        if sys.argv[i] == "--token" and i + 1 < len(sys.argv):
            args["token"] = sys.argv[i + 1]
            i += 2
        elif sys.argv[i] == "--sheets" and i + 1 < len(sys.argv):
            args["sheets"] = sys.argv[i + 1]
            i += 2
        elif sys.argv[i] == "--input" and i + 1 < len(sys.argv):
            args["input"] = sys.argv[i + 1]
            i += 2
        elif sys.argv[i] == "--output" and i + 1 < len(sys.argv):
            args["output"] = sys.argv[i + 1]
            i += 2
        elif sys.argv[i] == "--bg" and i + 1 < len(sys.argv):
            args["bg"] = sys.argv[i + 1]
            i += 2
        elif sys.argv[i] == "--start-row" and i + 1 < len(sys.argv):
            args["start_row"] = int(sys.argv[i + 1])
            i += 2
        elif sys.argv[i] == "--regions" and i + 1 < len(sys.argv):
            args["regions"] = sys.argv[i + 1]
            i += 2
        else:
            i += 1
    return args


def _parse_regions_param(regions_str, sheet_name):
    """解析 --regions 参数，为指定 sheet 返回区域配置。"""
    if not regions_str:
        return []
    for entry in regions_str.split(","):
        parts = entry.strip().split(":")
        if len(parts) >= 2 and parts[0] == sheet_name:
            code = parts[1].strip()
            return [("__auto__", code)]
    return []


def process_sheet(name, route, data, regions):
    """处理一个sheet的数据。goodcase不排除，标记为goodcase并计入统计。"""
    results = []
    goodcases = 0
    for row in data:
        r = row["row"]
        desc = row.get("desc", "")
        if not desc or not str(desc).strip():
            continue
        bg_color = row.get("bg_color", "")
        time_str = row.get("time", "")
        region = get_region(r, regions)

        if region is None:
            print(f"  ⚠️ [{name}] Row{r} 无法确定区域，标记为「未分类」")
            region = "未分类"

        is_good = is_goodcase(desc, bg_color)
        if is_good:
            goodcases += 1

        is_non_desc = is_non_description(desc, time_str)
        primary_cat, secondary_cats = classify(desc)
        is_bad = is_badcase_bg(bg_color)

        results.append({
            "sheet": name,
            "route": route,
            "row": r,
            "desc": desc,
            "category": primary_cat,
            "secondary_categories": secondary_cats,
            "region": region,
            "bg_color": bg_color,
            "is_badcase": is_bad,
            "is_goodcase": is_good,
            "is_non_description": is_non_desc,
            "trigger": row.get("trigger", ""),
            "jira": row.get("jira", ""),
            "trigger_url": row.get("trigger_url", ""),
            "jira_url": row.get("jira_url", ""),
        })

    return results, goodcases


def process_stats(token="", sheets="", regions="", output="", bg="", input_file="", start_row=18):
    """主处理函数：飞书直读或JSON输入 → 统计分类 → 返回统计数据dict。

    参数：
        token: 飞书 spreadsheet token（飞书直读模式）
        sheets: sheet名称列表，逗号分隔（飞书直读模式）
        regions: 区域配置，格式 "sheet名:1/2/3"（1=城区,2=高速,3=混合）
        output: 输出文件路径（可选，不传则不写文件）
        bg: 背景色覆盖文件路径（可选）
        input_file: JSON输入文件路径（JSON模式，向后兼容）
        start_row: 数据起始行

    返回：统计数据dict，可直接传给 gen_document()
    """
    if not output:
        # 默认文件名自动带车辆标识，禁止回退无标识的 stats_output.json
        if sheets:
            first_sheet = [s.strip() for s in sheets.split(",") if s.strip()][0]
            output = "stats_%s.json" % first_sheet
        elif input_file:
            output = "stats_%s.json" % os.path.splitext(os.path.basename(input_file))[0]
        else:
            output = "stats_output.json"
    output_path = output if os.path.isabs(output) else os.path.join(_SKILL_DIR, output)
    args = {"token": token, "sheets": sheets, "regions": regions,
            "output": output_path, "bg": bg,
            "input": input_file, "start_row": start_row}

    ensure_utf8_stdio()
    print("=" * 60)
    print("路测跟车记录统计")
    print("=" * 60)

    # ---- 加载输入数据 ----
    if args["token"] and args["sheets"]:
        from references.feishu_reader import read_spreadsheet
        sheet_names = [s.strip() for s in args["sheets"].split(",") if s.strip()]
        print(f"📡 飞书直读模式: token={args['token'][:10]}..., sheets={sheet_names}")
        input_data = read_spreadsheet(args["token"], sheet_names, start_row=args["start_row"])
    elif args["input"]:
        print(f"📂 JSON 输入模式: {args['input']}")
        with open(args["input"], "r", encoding="utf-8") as f:
            input_data = json.load(f)
    else:
        raise ValueError("必须指定 token+sheets（飞书直读）或 input（JSON文件）")

    report_date = input_data.get("date", "")
    vehicles = input_data.get("vehicles", [])

    all_results = []
    all_goodcases = 0
    sheet_stats = []
    skipped_sheets = []
    requested_names = [v["name"] for v in vehicles]

    for v in vehicles:
        name = v["name"]
        route = v.get("route", "")
        records = v.get("records", [])

        data = [{"row": r["row"], "time": r.get("time", ""), "desc": r.get("desc", ""),
                 "trigger": r.get("trigger", ""), "jira": r.get("jira", ""),
                 "trigger_url": r.get("trigger_url", ""), "jira_url": r.get("jira_url", ""),
                 "bg_color": r.get("bg_color", ""), "region_marker": r.get("region_marker", "")} for r in records]

        regions_cfg = v.get("regions", [])
        if regions_cfg:
            regions = [(r["start"], r["end"], r["type"]) for r in regions_cfg]
        else:
            regions = []

        if not regions:
            raw_rows = [({
                "row": r["row"],
                "time": r.get("time", ""),
                "desc": r.get("desc", ""),
                "region_marker": r.get("region_marker", ""),
            }, r["row"], r.get("time", ""), r.get("desc", "")) for r in records]
            detected = auto_detect_regions(raw_rows)
            # None（第一标记行之前有数据）和 []（无标记行）都走询问/手动指定流程
            if detected is None or detected == []:
                # 优先尝试 --regions 参数
                manual_regions = _parse_regions_param(args.get("regions", ""), name)
                if manual_regions:
                    first_row = records[0]["row"] if records else 18
                    last_row = records[-1]["row"] if records else 100
                    code = manual_regions[0][1]
                    if code == "1":
                        regions = [(first_row, last_row, "城区")]
                    elif code == "2":
                        regions = [(first_row, last_row, "高速")]
                    elif code == "3":
                        print(f"📌 {name}: --regions 参数指定为混合路段，需手动输入区间")
                        regions = prompt_user_for_region(name, raw_rows)
                        if regions is None:
                            skipped_sheets.append(name)
                            continue
                    else:
                        regions = []
                    if regions:
                        print(f"📌 {name}: 使用 --regions 参数指定为: {regions}")
                    else:
                        skipped_sheets.append(name)
                        continue
                else:
                    # 无 --regions 参数 → 询问用户（非交互环境会直接返回 None）
                    if detected is None:
                        print(f"⚠️ {name}: 第一个标记行之前有数据，无法确定区域，需要手动确认")
                    regions = prompt_user_for_region(name, raw_rows)
                    if regions is None:
                        skipped_sheets.append(name)
                        continue
            else:
                regions = detected
                print(f"📌 {name}: 自动检测到 {len(regions)} 个区域段")

        r, g = process_sheet(name, route, data, regions)
        valid_results = [x for x in r if not x.get("is_non_description", False)]
        gc_results = [x for x in valid_results if x.get("is_goodcase", False)]
        all_results.extend(valid_results)
        all_goodcases += len(gc_results)

        chengqu = [x for x in valid_results if x["region"] == "城区"]
        gaosu = [x for x in valid_results if x["region"] == "高速"]
        unclassified = [x for x in valid_results if x["region"] == "未分类"]

        if unclassified:
            print(f"  ⚠️ {name}: {len(unclassified)} 条记录区域未分类，行号: {[x['row'] for x in unclassified[:5]]}")

        sheet_stats.append({
            "name": name,
            "route": route,
            "total": len(valid_results),
            "chengqu": len(chengqu),
            "gaosu": len(gaosu),
            "unclassified": len(unclassified),  # 新增字段
            "goodcases": len(gc_results),
        })

        print(f"\n{name} ({route}): 总计{len(valid_results)}条 (城区{len(chengqu)}, 高速{len(gaosu)}, 其中goodcase{len(gc_results)}条)")

    total_chengqu = sum(s["chengqu"] for s in sheet_stats)
    total_gaosu = sum(s["gaosu"] for s in sheet_stats)
    total_all = sum(s["total"] for s in sheet_stats)

    print(f"\n=== 总览 ===")
    print(f"合计: {total_all}条 (城区{total_chengqu}, 高速{total_gaosu}, 其中goodcase{all_goodcases}条)")
    if skipped_sheets:
        print(f"⚠️ 请求 {len(requested_names)} 个 sheet，实际处理 {len(sheet_stats)} 个，跳过 {len(skipped_sheets)} 个: {', '.join(skipped_sheets)}")

    safety_cats = SAFETY_CATEGORIES
    # 排除 goodcase：正面评价不应计入"安全问题"
    safety_items = [x for x in all_results
                    if x["category"] in safety_cats and not x.get("is_goodcase")]
    print(f"\n=== 安全类问题 ===")
    print(f"安全类问题共{len(safety_items)}条:")
    for item in safety_items:
        bad_mark = "‼️底色标记重点" if item["is_badcase"] else ""
        print(f"  [{item['sheet']}] Row{item['row']} [{item['region']}] {item['desc']}  {bad_mark}")

    index = index_by_sheet_region(all_results)
    # TOP10 排名排除 goodcase（与 gen_doc.py 对齐）
    chengqu_items = [x for x in index["by_region"].get("城区", []) if not x.get("is_goodcase")]
    gaosu_items = [x for x in index["by_region"].get("高速", []) if not x.get("is_goodcase")]

    chengqu_counter = count_by_category(chengqu_items)
    gaosu_counter = count_by_category(gaosu_items)

    print(f"\n=== 城区 TOP 10 (共{len(chengqu_items)}条) ===")
    sorted_chengqu = sorted(chengqu_counter.items(), key=lambda x: x[1]["count"], reverse=True)
    for i, (cat, info) in enumerate(sorted_chengqu[:10]):
        pct = info["count"] / len(chengqu_items) * 100 if len(chengqu_items) > 0 else 0
        summary = gen_summary(info["items"], cat)
        print(f"  {i+1}. {cat}: {info['count']}条 ({pct:.1f}%) - {summary}")

    print(f"\n=== 高速 TOP 10 (共{len(gaosu_items)}条) ===")
    sorted_gaosu = sorted(gaosu_counter.items(), key=lambda x: x[1]["count"], reverse=True)
    for i, (cat, info) in enumerate(sorted_gaosu[:10]):
        pct = info["count"] / len(gaosu_items) * 100 if len(gaosu_items) > 0 else 0
        summary = gen_summary(info["items"], cat)
        print(f"  {i+1}. {cat}: {info['count']}条 ({pct:.1f}%) - {summary}")

    print(f"\n=== 各车详情 ===")
    for s in sheet_stats:
        car_items = index["by_sheet"].get(s["name"], [])
        chengqu = index["by_sheet_region"].get((s["name"], "城区"), [])
        gaosu = index["by_sheet_region"].get((s["name"], "高速"), [])
        print(f"\n--- {s['name']} ({s['route']}): {len(car_items)}条 (城区{len(chengqu)}, 高速{len(gaosu)}) ---")
        cq_counter = count_by_category(chengqu)
        gs_counter = count_by_category(gaosu)
        if chengqu:
            print("  城区:")
            for cat, info in sorted(cq_counter.items(), key=lambda x: x[1]["count"], reverse=True):
                print(f"    {cat}: {info['count']}条")
        if gaosu:
            print("  高速:")
            for cat, info in sorted(gs_counter.items(), key=lambda x: x[1]["count"], reverse=True):
                print(f"    {cat}: {info['count']}条")

    if args["bg"]:
        override_bg_colors(all_results, safety_items, args["bg"])
        all_goodcases = sum(1 for x in all_results if x.get("is_goodcase"))
        for s in sheet_stats:
            s["goodcases"] = sum(1 for x in all_results if x.get("is_goodcase") and x["sheet"] == s["name"])

    # bg_source: "file"=从 --bg 文件覆盖；"feishu_api"=飞书直读时已读取真实 bg；"none"=CSV 解析（不准）
    if args["bg"]:
        bg_source = "file"
    elif args["token"]:
        bg_source = "feishu_api"
    else:
        bg_source = "none"
    # 保留 _bg_overridden 用于向后兼容（gen_doc.py 检查），语义为"bg 已确定，无需再覆盖"
    _bg_overridden = bg_source in ("file", "feishu_api")

    output_data = {
        "_bg_overridden": _bg_overridden,
        "bg_source": bg_source,  # 新增
        "report_date": report_date,
        "sheet_stats": sheet_stats,
        "total": {"all": total_all, "chengqu": total_chengqu, "gaosu": total_gaosu, "goodcases": all_goodcases},
        "safety_items": safety_items,
        "goodcase_items": [x for x in all_results if x.get("is_goodcase", False)],
        "chengqu_top10": [(cat, {"count": info["count"], "items": info["items"]}) for cat, info in sorted_chengqu[:10]],
        "gaosu_top10": [(cat, {"count": info["count"], "items": info["items"]}) for cat, info in sorted_gaosu[:10]],
        "all_results": all_results,
    }

    if args["output"]:
        with open(args["output"], "w", encoding="utf-8") as f:
            json.dump(output_data, f, ensure_ascii=False, indent=2, default=str)
        print(f"\n统计结果已写入 {args['output']}")

    return output_data


def fix_secondary_categories(stats):
    """Step 2.5 AI 修改 category 后，清理 secondary_categories 中的主类别本身。
    供 SKILL.md 流程显式调用。

    用法：
        from scripts.process_data import fix_secondary_categories
        stats = fix_secondary_categories(stats)
    """
    for item in stats.get("all_results", []):
        primary = item.get("category")
        secondary = item.get("secondary_categories", [])
        if primary and secondary:
            item["secondary_categories"] = [s for s in secondary if s != primary]
    return stats


# ============================================================
# 命令行入口
# ============================================================
if __name__ == "__main__":
    args = parse_args()
    process_stats(
        token=args["token"],
        sheets=args["sheets"],
        regions=args["regions"],
        output=args["output"],
        bg=args["bg"],
        input_file=args["input"],
        start_row=args["start_row"],
    )
