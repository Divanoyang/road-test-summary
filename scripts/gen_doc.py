# -*- coding: utf-8 -*-
"""路测文档生成模块 — 合并链接、生成飞书文档XML、自检。

用法（安装后）：
    from road_test_summary import process_stats, gen_document

    stats = process_stats(token="xxx", sheets="0801-CA056", regions="0801-CA056:1")
    result = gen_document(stats=stats)

命令行模式（兼容）：
    python gen_doc.py --stats stats_output.json [--links links.json --cells cells.json --bg bg.json]
"""
import json
import sys
import os
import re as _re
from collections import defaultdict

# Import shared modules from references directory
_SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SKILL_DIR not in sys.path:
    sys.path.insert(0, _SKILL_DIR)
from references.console_utils import ensure_utf8_stdio
from references.keyword_rules import SAFETY_CATEGORIES
from references.line_crossing_summary import gen_summary, gen_yaline_summary
from references.self_check import run_self_check
from references.stats_utils import count_by_category, index_by_sheet_region


def parse_args():
    args = {
        "stats": "stats_output.json",
        "links": "",
        "cells": "",
        "bg": "",
        "output_prefix": "",
    }
    i = 1
    while i < len(sys.argv):
        if sys.argv[i] == "--stats" and i + 1 < len(sys.argv):
            args["stats"] = sys.argv[i + 1]
            i += 2
        elif sys.argv[i] == "--links" and i + 1 < len(sys.argv):
            args["links"] = sys.argv[i + 1]
            i += 2
        elif sys.argv[i] == "--cells" and i + 1 < len(sys.argv):
            args["cells"] = sys.argv[i + 1]
            i += 2
        elif sys.argv[i] == "--bg" and i + 1 < len(sys.argv):
            args["bg"] = sys.argv[i + 1]
            i += 2
        elif sys.argv[i] == "--output-prefix" and i + 1 < len(sys.argv):
            args["output_prefix"] = sys.argv[i + 1]
            i += 2
        else:
            i += 1
    return args


def esc(text):
    if not text:
        return ""
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def make_link(url, text):
    if not url:
        return ""
    safe_url = url.replace(chr(34), chr(38)+chr(35)+chr(51)+chr(52)+chr(59))
    safe_text = esc(text) if text else "链接"
    return f'<a href="{safe_url}">{safe_text}</a>'

def extract_jira_name(url, fallback_text):
    if fallback_text:
        return fallback_text
    if url:
        # 通用 jira key 格式：大写字母+横杠+数字（如 MONO-123、PROJ-456）
        m = _re.search(r'([A-Z][A-Z0-9]+-\d+)', url)
        if m:
            return m.group(1)
    return ""

def extract_trigger_name(url, fallback_text):
    if fallback_text:
        return fallback_text
    if url:
        # 先剥离 query/hash，再取最后一段路径
        clean_url = _re.sub(r'[?#].*$', '', url)
        m = _re.search(r'/([^/]+)$', clean_url)
        if m:
            return m.group(1)
        m = _re.search(r'itemId=([a-f0-9]+)', url)
        if m:
            return m.group(1)
    return ""

def make_trigger_only(item, badcase_only=False):
    if badcase_only and not item.get("is_badcase", False):
        return ""
    jira_url = item.get("jira_url", "")
    if jira_url:
        return ""
    trigger_url = item.get("trigger_url", "")
    trigger_text = extract_trigger_name(trigger_url, item.get("trigger", ""))
    if trigger_url and trigger_text:
        return make_link(trigger_url, trigger_text)
    return ""

def make_jira_only(item, badcase_only=False):
    if badcase_only and not item.get("is_badcase", False):
        return ""
    jira_url = item.get("jira_url", "")
    jira_text = extract_jira_name(jira_url, item.get("jira", ""))
    if jira_url and jira_text:
        return make_link(jira_url, jira_text)
    return ""

def make_category_trigger_links(items, badcase_only=False):
    links = []
    for item in items:
        link = make_trigger_only(item, badcase_only=badcase_only)
        if link:
            links.append(link)
    return "<br/>".join(links)

def make_category_jira_links(items, badcase_only=False):
    links = []
    for item in items:
        link = make_jira_only(item, badcase_only=badcase_only)
        if link:
            links.append(link)
    return "<br/>".join(links)


def gen_document(stats=None, stats_file="", links_file="", cells_file="", bg_file="", output_prefix=""):
    """主处理函数：加载统计数据 → 生成XML → 自检。

    参数：
        stats: process_stats() 返回的统计数据dict（优先使用）
        stats_file: 统计数据文件路径（当 stats 为空时从文件加载）
        links_file: 链接配置文件（可选，飞书直读模式不需要）
        cells_file: 单元格文本文件（可选）
        bg_file: 背景色文件（可选）
        output_prefix: 输出文件名前缀（如 "0813-CA077"），用于多会话隔离，防止同名文件互相覆盖

    返回：dict，包含 part1~part4 的 XML 字符串和自检结果
    """
    ensure_utf8_stdio()
    # ---- 1. 加载数据 ----
    if stats is None and stats_file:
        # 相对路径统一解析到 skill 目录（与 process_stats 的输出位置一致）
        if not os.path.isabs(stats_file):
            stats_file = os.path.join(_SKILL_DIR, stats_file)
        with open(stats_file, "r", encoding="utf-8") as f:
            data = json.load(f)
    elif stats is not None:
        data = stats
    else:
        raise ValueError("必须提供 stats 或 stats_file")

    # 自动推导输出文件前缀 — 从数据中的车辆名生成，调用者无需手动传 output_prefix
    _sheet_names = [s["name"] for s in data.get("sheet_stats", [])]
    if not output_prefix:
        # 多车用下划线拼接，单车直接用那辆车名
        output_prefix = "_".join(_sheet_names) if len(_sheet_names) > 1 else (_sheet_names[0] if _sheet_names else "")
    print(f"📁 输出文件前缀: {output_prefix}")

    link_files = {}
    cell_texts = {}
    bg_colors = {}

    if links_file and os.path.exists(links_file):
        with open(links_file, "r", encoding="utf-8") as f:
            link_files = json.load(f)
    if cells_file and os.path.exists(cells_file):
        with open(cells_file, "r", encoding="utf-8") as f:
            cell_texts = json.load(f)
    if bg_file and os.path.exists(bg_file):
        with open(bg_file, "r", encoding="utf-8") as f:
            bg_colors = json.load(f)

    # ---- 2. 合并链接和背景色 ----
    # _bg_overridden=True 表示 process_data 已通过 --bg 文件或飞书 API 获取真实 bg，
    # 此处无需再用 --bg 文件重复覆盖
    if bg_file and not data.get("_bg_overridden", False):
        from references.bg_color_override import override_bg_colors
        override_bg_colors(data["all_results"], data["safety_items"], bg_file)

    for item in data["all_results"]:
        sheet = item["sheet"]
        row = str(item["row"])
        links = link_files.get(sheet, {}).get(row, {})
        texts = cell_texts.get(sheet, {}).get(row, {})
        if links.get("0"):
            item["trigger_url"] = links["0"]
        if links.get("1"):
            item["jira_url"] = links["1"]
        if texts.get("0"):
            item["trigger"] = texts["0"]
        if texts.get("1"):
            item["jira"] = texts["1"]

    safety_cats = SAFETY_CATEGORIES
    # 排除 goodcase：与 process_data.py 的过滤逻辑保持一致
    data["safety_items"] = [x for x in data["all_results"]
                            if x["category"] in safety_cats and not x.get("is_goodcase")]

    index = index_by_sheet_region(data["all_results"])

    # ---- 3. 生成XML ----
    sheet_stats = data["sheet_stats"]
    total = data["total"]
    safety_items = data["safety_items"]

    chengqu_items = index["by_region"].get("城区", [])
    gaosu_items = index["by_region"].get("高速", [])

    cq_for_ranking = [x for x in chengqu_items if not x.get("is_goodcase")]
    gs_for_ranking = [x for x in gaosu_items if not x.get("is_goodcase")]
    cq_counter = count_by_category(cq_for_ranking)
    gs_counter = count_by_category(gs_for_ranking)

    # ---- Part 1: 总览 ----
    colgroup_6col = '<colgroup><col span="1" width="120"/><col span="1" width="150"/><col span="1" width="60"/><col span="1" width="60"/><col span="1" width="60"/><col span="1" width="200"/></colgroup>'
    report_date = data.get("report_date", "")
    car_count = len(sheet_stats)
    date_str = f"{report_date} " if report_date else ""
    part1 = f"""<h1>一、总览</h1>
<p>{date_str}{car_count}车路测跟车问题汇总，共<strong>{total['all']}条</strong>（城区{total['chengqu']}条，高速{total['gaosu']}条），其中goodcase {total['goodcases']}条。</p>
<table>
""" + colgroup_6col + """
<thead><tr><th background-color="light-gray">车辆</th><th background-color="light-gray">测试路线</th><th background-color="light-gray">总数</th><th background-color="light-gray">城区</th><th background-color="light-gray">高速</th><th background-color="light-gray">主要问题类型</th></tr></thead>
<tbody>"""

    for s in sheet_stats:
        car_items = index["by_sheet"].get(s["name"], [])
        cc = count_by_category(car_items)
        top3 = sorted(cc.items(), key=lambda x: x[1]["count"], reverse=True)[:3]
        top_types = "、".join([f"{cat}({info['count']})" for cat, info in top3])
        part1 += f"""<tr><td>{esc(s['name'])}</td><td>{esc(s['route'])}</td><td>{s['total']}</td><td>{s['chengqu']}</td><td>{s['gaosu']}</td><td>{esc(top_types)}</td></tr>"""

    part1 += f"""<tr><td><strong>合计</strong></td><td>-</td><td><strong>{total['all']}</strong></td><td><strong>{total['chengqu']}</strong></td><td><strong>{total['gaosu']}</strong></td><td>-</td></tr>
</tbody>
</table>"""

    goodcase_items = [x for x in data.get("goodcase_items", []) if not x.get("is_non_description", False)]
    if goodcase_items:
        colgroup_6col_gc = '<colgroup><col span="1" width="120"/><col span="1" width="60"/><col span="1" width="60"/><col span="1" width="300"/><col span="1" width="200"/><col span="1" width="120"/></colgroup>'
        part1 += f"""
<h2>Goodcase 场景汇总</h2>
<p>本次测试共记录 {len(goodcase_items)} 条 goodcase（柠檬绿底色标记的正面评价），用于版本间对比：</p>
<table>
{colgroup_6col_gc}
<thead><tr><th background-color="light-gray">车辆</th><th background-color="light-gray">行号</th><th background-color="light-gray">区域</th><th background-color="light-gray">表现描述</th><th background-color="light-gray">trigger</th><th background-color="light-gray">jira</th></tr></thead>
<tbody>"""
        for item in goodcase_items:
            trigger_link = make_trigger_only(item)
            jira_link = make_jira_only(item)
            part1 += f"""<tr><td>{esc(item['sheet'])}</td><td>Row{item['row']}</td><td>{esc(item['region'])}</td><td>{esc(item['desc'])}</td><td>{trigger_link}</td><td>{jira_link}</td></tr>"""
        part1 += """</tbody>
</table>"""

    # ---- Part 2: 安全类问题 ----
    colgroup_7col = '<colgroup><col span="1" width="100"/><col span="1" width="60"/><col span="1" width="60"/><col span="1" width="300"/><col span="1" width="100"/><col span="1" width="150"/><col span="1" width="120"/></colgroup>'
    part2 = f"""<h1>二、安全类问题汇总</h1>
<callout emoji="🔴" background-color="light-red" border-color="red">
<p><strong>⚠️ 安全类问题共{len(safety_items)}条，涉及碰撞风险/安全接管、鬼探头等场景，需重点关注。</strong></p>
</callout>
<table>
""" + colgroup_7col + """
<thead><tr><th background-color="light-gray">车辆</th><th background-color="light-gray">行号</th><th background-color="light-gray">区域</th><th background-color="light-gray">现象描述</th><th background-color="light-gray">底色标记</th><th background-color="light-gray">trigger</th><th background-color="light-gray">jira</th></tr></thead>
<tbody>"""

    for item in safety_items:
        bad_mark = "‼️底色标记重点" if item.get("is_badcase") else ""
        trigger_link = make_trigger_only(item)
        jira_link = make_jira_only(item)
        part2 += f"""<tr><td>{esc(item['sheet'])}</td><td>Row{item['row']}</td><td>{esc(item['region'])}</td><td>{esc(item['desc'])}</td><td>{esc(bad_mark)}</td><td>{trigger_link}</td><td>{jira_link}</td></tr>"""

    part2 += """</tbody>
</table>"""

    # ---- Part 3: TOP问题 ----
    colgroup_7col_top = '<colgroup><col span="1" width="50"/><col span="1" width="150"/><col span="1" width="50"/><col span="1" width="60"/><col span="1" width="200"/><col span="1" width="200"/><col span="1" width="120"/></colgroup>'
    part3 = """<h1>三、TOP问题</h1>
<h2>城区 Top 10</h2>
<table>
""" + colgroup_7col_top + """
<thead><tr><th background-color="light-gray">排名</th><th background-color="light-gray">类型</th><th background-color="light-gray">条数</th><th background-color="light-gray">占比</th><th background-color="light-gray">典型场景</th><th background-color="light-gray">trigger</th><th background-color="light-gray">jira</th></tr></thead>
<tbody>"""

    sorted_cq = sorted(cq_counter.items(), key=lambda x: x[1]["count"], reverse=True)[:10]
    for i, (cat, info) in enumerate(sorted_cq):
        pct = info["count"] / len(cq_for_ranking) * 100 if len(cq_for_ranking) > 0 else 0
        summary = esc(gen_summary(info["items"], cat)).replace(chr(10), '<br/>')
        triggers = make_category_trigger_links(info["items"], badcase_only=True)
        jiras = make_category_jira_links(info["items"], badcase_only=True)
        part3 += f"""<tr><td>{i+1}</td><td>{esc(cat)}</td><td>{info['count']}</td><td>{pct:.1f}%</td><td>{summary}</td><td>{triggers}</td><td>{jiras}</td></tr>"""

    part3 += """</tbody>
</table>"""

    part3 += """<h2>高速 Top 10</h2>
<table>
""" + colgroup_7col_top + """
<thead><tr><th background-color="light-gray">排名</th><th background-color="light-gray">类型</th><th background-color="light-gray">条数</th><th background-color="light-gray">占比</th><th background-color="light-gray">典型场景</th><th background-color="light-gray">trigger</th><th background-color="light-gray">jira</th></tr></thead>
<tbody>"""

    sorted_gs = sorted(gs_counter.items(), key=lambda x: x[1]["count"], reverse=True)[:10]
    for i, (cat, info) in enumerate(sorted_gs):
        pct = info["count"] / len(gs_for_ranking) * 100 if len(gs_for_ranking) > 0 else 0
        summary = esc(gen_summary(info["items"], cat)).replace(chr(10), '<br/>')
        triggers = make_category_trigger_links(info["items"], badcase_only=True)
        jiras = make_category_jira_links(info["items"], badcase_only=True)
        part3 += f"""<tr><td>{i+1}</td><td>{esc(cat)}</td><td>{info['count']}</td><td>{pct:.1f}%</td><td>{summary}</td><td>{triggers}</td><td>{jiras}</td></tr>"""

    part3 += """</tbody>
</table>"""

    def _region_summary(items_for_ranking, sorted_top, region_name):
        """生成区域 TOP3 总结段落，区域为空时返回友好提示（避免 IndexError / 除零）。"""
        if not items_for_ranking or not sorted_top:
            return f"<p><strong>{region_name}总结：</strong>本次测试{region_name}场景无有效数据。</p>"
        total = len(items_for_ranking)
        top3 = sorted_top[:3]
        top3_str = "、".join([f"{esc(cat)}({info['count']}条,{info['count']/total*100:.1f}%)" for cat, info in top3])
        top1_name = esc(top3[0][0])
        top1_pct = top3[0][1]['count'] / total * 100
        top3_pct = sum(x[1]['count'] for x in top3) / total * 100
        return (f"<p><strong>{region_name}总结：</strong>前{len(top3)}类问题{top3_str}，"
                f"合计占{region_name}总数{top3_pct:.1f}%。{top1_name}占比{top1_pct:.1f}%，需重点关注。</p>")

    part3 += _region_summary(cq_for_ranking, sorted_cq, "城区")
    part3 += _region_summary(gs_for_ranking, sorted_gs, "高速")

    # ---- Part 4: 各车详情 ----
    colgroup_5col_detail = '<colgroup><col span="1" width="150"/><col span="1" width="50"/><col span="1" width="300"/><col span="1" width="200"/><col span="1" width="120"/></colgroup>'
    part4 = "<h1>四、各车详情</h1>"

    for s in sheet_stats:
        car_items = index["by_sheet"].get(s["name"], [])
        cq = index["by_sheet_region"].get((s["name"], "城区"), [])
        gs = index["by_sheet_region"].get((s["name"], "高速"), [])

        part4 += f"""<h2>{esc(s['name'])}（{esc(s['route'])}）— {len(car_items)}条（城区{len(cq)}，高速{len(gs)}）</h2>"""

        cq_c = count_by_category(cq)
        gs_c = count_by_category(gs)

        if cq:
            part4 += """<h3>城区</h3>
<table>
""" + colgroup_5col_detail + """
<thead><tr><th background-color="light-gray">类别</th><th background-color="light-gray">条数</th><th background-color="light-gray">摘要</th><th background-color="light-gray">trigger</th><th background-color="light-gray">jira</th></tr></thead>
<tbody>"""
            for cat, info in sorted(cq_c.items(), key=lambda x: x[1]["count"], reverse=True):
                gc_count = sum(1 for x in info["items"] if x.get("is_goodcase"))
                cat_label = esc(cat) + (" ✅goodcase" if gc_count else "")
                summary = esc(gen_summary(info["items"], cat)).replace(chr(10), '<br/>')
                triggers = make_category_trigger_links(info["items"], badcase_only=False)
                jiras = make_category_jira_links(info["items"], badcase_only=False)
                part4 += f"""<tr><td>{cat_label}</td><td>{info['count']}</td><td>{summary}</td><td>{triggers}</td><td>{jiras}</td></tr>"""
            part4 += """</tbody>
</table>"""

        if gs:
            part4 += """<h3>高速</h3>
<table>
""" + colgroup_5col_detail + """
<thead><tr><th background-color="light-gray">类别</th><th background-color="light-gray">条数</th><th background-color="light-gray">摘要</th><th background-color="light-gray">trigger</th><th background-color="light-gray">jira</th></tr></thead>
<tbody>"""
            for cat, info in sorted(gs_c.items(), key=lambda x: x[1]["count"], reverse=True):
                gc_count = sum(1 for x in info["items"] if x.get("is_goodcase"))
                cat_label = esc(cat) + (" ✅goodcase" if gc_count else "")
                summary = esc(gen_summary(info["items"], cat)).replace(chr(10), '<br/>')
                triggers = make_category_trigger_links(info["items"], badcase_only=False)
                jiras = make_category_jira_links(info["items"], badcase_only=False)
                part4 += f"""<tr><td>{cat_label}</td><td>{info['count']}</td><td>{summary}</td><td>{triggers}</td><td>{jiras}</td></tr>"""
            part4 += """</tbody>
</table>"""

    print("XML content generated with trigger/jira links:")
    print(f"  part1: {len(part1)} chars")
    print(f"  part2: {len(part2)} chars")
    print(f"  part3: {len(part3)} chars")
    print(f"  part4: {len(part4)} chars")

    # ---- 4. 写文件（支持 output_prefix 会话隔离） ----
    _p = f"{output_prefix}_" if output_prefix else ""
    # 输出固定写入 skill 目录（与 SKILL.md Step 0 清理路径一致），不依赖运行时 CWD
    for _name, _content in (
        ("part1_overview.xml", part1),
        ("part2_safety.xml", part2),
        ("part3_top.xml", part3),
        ("part4_detail.xml", part4),
    ):
        _path = os.path.join(_SKILL_DIR, _p + _name)
        with open(_path, "w", encoding="utf-8") as f:
            f.write(_content)
        print(f"  写入 {_path}")

    # ---- 5. 自检 ----
    xml_parts = {
        'part1': part1,
        'part2': part2,
        'part3': part3,
        'part4a': part4,
        'part4b': '',
    }

    self_check_passed = run_self_check(xml_parts, data)

    if not self_check_passed:
        print("\n*** 自检未通过，停止输出 ***")
        return {"passed": False, "parts": xml_parts}
    else:
        print("\n自检通过，准备写入飞书文档")
        return {"passed": True, "parts": xml_parts, "data": data}


# ============================================================
# 命令行入口
# ============================================================
if __name__ == "__main__":
    args = parse_args()
    result = gen_document(
        stats_file=args["stats"],
        links_file=args["links"],
        cells_file=args["cells"],
        bg_file=args["bg"],
        output_prefix=args["output_prefix"],
    )
    if not result["passed"]:
        sys.exit(1)
