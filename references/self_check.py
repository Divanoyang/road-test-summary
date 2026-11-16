# -*- coding: utf-8 -*-
"""输出自检逻辑 — 19 项写入前检查（S1~S6 + C1~C13）+ 写入后回读检查。
此文件作为 SKILL.md 的参考实现，临时对话中 AI 生成脚本时应直接引用或复制本文件内容。

使用方式：
  # 写入前检查（XML 级别，S1~S6 结构 + C1~C13 内容 = 19 项）
  from references.self_check import run_self_check
  passed = run_self_check(xml_parts, data)
  if not passed:
      sys.exit(1)

  # 写入后回读检查（docs +fetch 读取飞书实际渲染内容）
  from references.self_check import run_post_write_check
  issues = run_post_write_check(doc_token, data)
  if issues:
      for issue in issues:
          if issue['level'] == 'ERROR':
              print(f"需要修正: {issue['detail']}")
"""
import re
import json
import subprocess
import os
from collections import defaultdict

from references.console_utils import ensure_utf8_stdio

# 复用 feishu_reader 的 lark-cli 查找逻辑（找不到时返回 None 而非抛错）
def _find_lark_cli():
    from shutil import which
    env_path = os.environ.get("LARK_CLI", "")
    if env_path and os.path.exists(env_path):
        return env_path
    path = which("lark-cli")
    if path:
        return path
    home = os.path.expanduser("~")
    connector_dir = os.path.join(home, ".workbuddy", "binaries", "node", "cli-connector-packages")
    for p in [
        os.path.join(connector_dir, "lark-cli.cmd"),
        os.path.join(connector_dir, "lark-cli"),
        os.path.join(home, ".workbuddy", "bin", "lark-cli"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "lark-cli", "lark-cli.exe"),
    ]:
        if p and os.path.exists(p):
            return p
    return None


def count_th_in_first_thead(xml_str):
    """统计 XML 中第一个 <thead> 里的 <th> 数量"""
    m = re.search(r'<thead>(.*?)</thead>', xml_str, re.S)
    if not m:
        return 0
    return len(re.findall(r'<th', m.group(1)))


def check(id, condition, detail):
    """单项检查"""
    status = "PASS" if condition else "FAIL"
    print(f"  [{status}] {id}: {detail}")
    return {"id": id, "pass": condition, "detail": detail}


def run_self_check(xml_parts, data):
    """执行全部 19 项自检（S1~S6 结构 + C1~C13 内容）。任何一项 FAIL → 返回 False。"""
    print("\n=== 输出自检 ===")
    results = []

    # ---- 结构检查 S1~S6 ----

    # S1: 总览表 6 列
    th_count = count_th_in_first_thead(xml_parts.get('part1', ''))
    results.append(check("S1", th_count == 6, f"总览表{th_count}列"))

    # S2: 安全类表 7 列含 trigger/jira
    th_count = count_th_in_first_thead(xml_parts.get('part2', ''))
    has_tj = 'trigger' in xml_parts.get('part2', '') and 'jira' in xml_parts.get('part2', '')
    results.append(check("S2", th_count == 7 and has_tj, f"安全类表{th_count}列, 含trigger/jira: {has_tj}"))

    # S3: 各车详情表 5 列
    detail_xml = xml_parts.get('part4a', '') + xml_parts.get('part4b', '')
    theads = re.findall(r'<thead>(.*?)</thead>', detail_xml, re.S)
    detail_th_counts = [len(re.findall(r'<th', t)) for t in theads]
    all_5 = all(c == 5 for c in detail_th_counts) if detail_th_counts else False
    has_tj_detail = 'trigger' in detail_xml and 'jira' in detail_xml
    results.append(check("S3", all_5 and has_tj_detail, f"详情表均5列: {all_5} ({detail_th_counts}), 含trigger/jira: {has_tj_detail}"))

    # S4: 所有表格有 colgroup
    all_xml = ''.join(xml_parts.values())
    tables = re.findall(r'<table>(.*?)</table>', all_xml, re.S)
    tables_with_cg = [t for t in tables if '<colgroup' in t]
    results.append(check("S4", len(tables) == len(tables_with_cg), f"所有表格有colgroup: {len(tables_with_cg)}/{len(tables)}"))

    # S5: 列宽数量匹配列数
    col_mismatch = []
    for i, t in enumerate(tables):
        col_count = len(re.findall(r'<col\s', t))
        thead_m = re.search(r'<thead>(.*?)</thead>', t, re.S)
        th_c = len(re.findall(r'<th', thead_m.group(1))) if thead_m else 0
        if col_count != th_c:
            col_mismatch.append(f"表{i}: col={col_count} th={th_c}")
    s5_detail = f"列宽数量匹配: {len(col_mismatch) == 0}"
    if col_mismatch:
        s5_detail += f" ({'; '.join(col_mismatch[:3])})"
    results.append(check("S5", len(col_mismatch) == 0, s5_detail))

    # S6: 四部分齐全
    all_nonempty = all(xml_parts.get(f'part{i}', '') for i in [1, 2, 3] if f'part{i}' in xml_parts)
    has_part4 = bool(xml_parts.get('part4a', ''))
    results.append(check("S6", all_nonempty and has_part4, f"四部分齐全: {all_nonempty and has_part4}"))

    # ---- 内容检查 C1~C11 ----

    # C1: trigger/jira 为超链接
    has_links = '<a href=' in all_xml
    results.append(check("C1", has_links, f"含超链接: {has_links}"))

    # C2: 有jira的行trigger留空（仅检查安全类表Part2的逐条行）
    # 注意：Part4各车详情表是类别聚合行，trigger列汇总无jira条目的链接，jira列汇总有jira条目的链接，
    # 同一行同时有两者是正常的，不应检查。
    safety_rows = re.findall(r'<tr>(.*?)</tr>', xml_parts.get('part2', ''), re.S)
    both_links_rows = []
    for r in safety_rows:
        # 通用 jira key 格式：大写字母+横杠+数字（如 MONO-123、PROJ-456）
        has_jira = 'jira' in r.lower() and '<a href=' in r and re.search(r'[A-Z][A-Z0-9]+-\d+', r)
        has_trigger = 'saturnv' in r.lower() and '<a href=' in r
        if has_jira and has_trigger:
            both_links_rows.append(r)
    results.append(check("C2", len(both_links_rows) == 0, f"jira行trigger留空: {len(both_links_rows)}行违规"))

    # C3: jira 显示名格式（通用 jira key 格式）
    jira_names = re.findall(r'<a href="[^"]*jira[^"]*">([^<]+)</a>', all_xml)
    bad_jira = [n for n in jira_names if not re.match(r'^[A-Z][A-Z0-9]+-\d+$', n)]
    results.append(check("C3", len(bad_jira) == 0, f"jira名称格式: {len(bad_jira)}个不合格" + (f" ({bad_jira[:3]})" if bad_jira else "")))

    # C4: trigger/jira 显示名格式 — 禁止死文字
    trigger_names = re.findall(r'<a href="[^"]*saturnv[^"]*">([^<]+)</a>', all_xml)
    bad_trigger = [n for n in trigger_names if 'item-details' in n or 'itemId=' in n or n == 'trigger' or n == 'jira']
    results.append(check("C4", len(bad_trigger) == 0, f"trigger/jira名称格式: {len(bad_trigger)}个不合格" + (f" ({bad_trigger[:3]})" if bad_trigger else "")))

    # C5: 底色标记
    badcase_count = sum(1 for item in data.get("safety_items", []) if item.get("is_badcase"))
    if badcase_count > 0:
        has_bad_mark = '底色标记重点' in xml_parts.get('part2', '')
        results.append(check("C5", has_bad_mark, f"底色标记标注: {has_bad_mark} ({badcase_count}个badcase)"))
    else:
        results.append(check("C5", True, "无badcase需标注, 跳过"))

    # C6: goodcase标记检查（goodcase不再排除，改为标记计入统计）
    goodcase_items = [x for x in data.get("all_results", []) if x.get("is_goodcase")]
    if goodcase_items:
        results.append(check("C6", True, f"goodcase标记: {len(goodcase_items)}条（已计入统计，不再排除）"))
    else:
        results.append(check("C6", True, "无goodcase, 跳过"))

    # C7: 多链接用 <br/> 分行
    detail_rows = re.findall(r'<tr>(.*?)</tr>', detail_xml, re.S)
    multi_link_rows = [r for r in detail_rows if r.count('<a href=') > 1]
    if multi_link_rows:
        has_br = '<br/>' in detail_xml
        results.append(check("C7", has_br, f"多链接行{len(multi_link_rows)}个, <br/>分行: {has_br}"))
    else:
        results.append(check("C7", True, "无多链接行, 跳过<br/>检查"))

    # C8: 链接 URL 双引号编码
    href_values = re.findall(r'href="([^"]*)"', all_xml)
    bare_quotes = [h for h in href_values if '"' in h.replace('&#34;', '')]
    results.append(check("C8", len(bare_quotes) == 0, f"URL裸双引号: {len(bare_quotes)}个"))

    # C9: 各车详情链接数不超过总记录数（全量贴链接后）
    detail_links = re.findall(r'<a href=', detail_xml)
    total_records = len(data.get("all_results", []))
    results.append(check("C9", len(detail_links) <= total_records, f"详情表链接数({len(detail_links)}) <= 总记录数({total_records})"))

    # C10: badcase 数量合理性
    badcase_by_sheet = defaultdict(int)
    for item in data.get("all_results", []):
        if item.get("is_badcase"):
            badcase_by_sheet[item["sheet"]] += 1
    too_few = [s for s, c in badcase_by_sheet.items() if c == 0]
    results.append(check("C10", len(too_few) == 0, f"各车badcase数: {dict(badcase_by_sheet)}" + (f", 0个badcase的车: {too_few}" if too_few else "")))

    # C11: 无"未分类"区域记录
    unclassified = [item for item in data.get("all_results", []) if item.get("region") == "未分类"]
    results.append(check("C11", len(unclassified) == 0, f"未分类区域记录: {len(unclassified)}条" + (f" (Row {[i['row'] for i in unclassified[:5]]})" if unclassified else "")))

    # C12: badcase 行无链接告警（trigger 和 jira 都为空时告警，不 FAIL）
    badcase_no_link = []
    for item in data.get("all_results", []):
        if item.get("is_badcase"):
            has_trigger = bool(item.get("trigger_url", "")) or bool(item.get("trigger", ""))
            has_jira = bool(item.get("jira_url", "")) or bool(item.get("jira", ""))
            if not has_trigger and not has_jira:
                badcase_no_link.append(f"{item['sheet']}:Row{item['row']}")
    # C12 是告警级别，不导致 FAIL
    if badcase_no_link:
        print(f"  [WARN] C12: {len(badcase_no_link)}个badcase行无链接: {badcase_no_link[:5]}")
        results.append({"id": "C12", "pass": True, "detail": f"badcase无链接告警: {len(badcase_no_link)}行 (WARN)"})
    else:
        results.append(check("C12", True, "badcase行均有链接"))

    # C13: TOP 表 trigger/jira 列链接检查（badcase_only=True 过滤是否生效）
    # 仅当该分类存在"带链接的 badcase"但 TOP 表未贴链接时才 FAIL
    part3 = xml_parts.get('part3', '')
    # 通过 <h2>城区/高速 Top 10</h2> 标题定位区域（不依赖表顺序假设，纯城区/纯高速场景安全）
    region_table_pairs = re.findall(
        r'<h2>(城区|高速)\s*Top\s*10</h2>\s*<table>(.*?)</table>',
        part3, re.S
    )

    # 构建分类→带链接badcase索引（按区域分组，避免城区 badcase 影响高速 TOP 表判断）
    # key: (region, category)，region 为 "城区" 或 "高速"
    badcase_with_links_by_cat = {}
    for item in data.get("all_results", []):
        if item.get("is_badcase"):
            has_link = bool(item.get("trigger_url", "")) or bool(item.get("jira_url", "")) or bool(item.get("trigger", "")) or bool(item.get("jira", ""))
            if has_link:
                cat = item["category"]
                region = item.get("region", "城区")
                key = (region, cat)
                badcase_with_links_by_cat[key] = badcase_with_links_by_cat.get(key, 0) + 1

    top_link_issues = []
    for table_region, table_xml in region_table_pairs:
        rows = re.findall(r'<tr>(.*?)</tr>', table_xml, re.S)
        for j, row in enumerate(rows):
            cells = re.findall(r'<td[^>]*>(.*?)</td>', row, re.S)
            if len(cells) >= 7:
                cat_name = re.sub(r'<[^>]+>', '', cells[1]).strip()
                trigger_cell = cells[5]
                jira_cell = cells[6]
                has_trigger_link = '<a href=' in trigger_cell if trigger_cell else False
                has_jira_link = '<a href=' in jira_cell if jira_cell else False
                # 仅当该分类在当前区域下存在带链接的 badcase 但 TOP 表链接为空时记录
                if not has_trigger_link and not has_jira_link:
                    if badcase_with_links_by_cat.get((table_region, cat_name), 0) > 0:
                        top_link_issues.append(f"{table_region}表行{j}: {cat_name}({badcase_with_links_by_cat[(table_region, cat_name)]}个{table_region}badcase有链接)")
    results.append(check("C13", len(top_link_issues) == 0, f"TOP表trigger/jira链接: {len(top_link_issues)}个分类为空" + (f"({top_link_issues[:3]})" if top_link_issues else "")))

    # ---- 汇总 ----
    failed = [r for r in results if not r['pass']]
    if failed:
        print(f"\n*** 自检失败: {len(failed)}项不合格 ***")
        for r in failed:
            print(f"  [FAIL] {r['id']}: {r['detail']}")
        return False
    print(f"\n*** 自检全部通过 ({len(results)}项) ***")
    return True


# ============================================================
# 写入后回读检查（docs +fetch 读取飞书实际渲染内容）
# ============================================================

def _fetch_doc_content(doc_token):
    """调用 lark-cli docs +fetch 读取飞书文档内容，返回 XML 字符串。"""
    lark_path = _find_lark_cli()
    if not lark_path:
        print(f"  [WARN] +fetch 失败: 找不到 lark-cli 可执行文件。请确认 lark-cli 已安装且在 PATH 中，或安装在 ~/.workbuddy/bin/ 下")
        return ""

    try:
        result = subprocess.run(
            [lark_path, "docs", "+fetch", "--doc", doc_token, "--as", "user", "--format", "json"],
            capture_output=True, text=True, timeout=30, encoding="utf-8"
        )
        if result.returncode != 0:
            stderr = result.stderr[:200] if result.stderr else "无 stderr 输出"
            print(f"  [WARN] +fetch 命令失败 (exit={result.returncode}): {stderr}")
            return ""

        data = json.loads(result.stdout)
        if data.get("ok"):
            return data.get("data", {}).get("document", {}).get("content", "")
        print(f"  [WARN] +fetch 失败: {data.get('error', {}).get('message', '未知错误')}")
        return ""
    except json.JSONDecodeError as e:
        print(f"  [WARN] +fetch 返回非 JSON 输出: {e}")
        return ""
    except subprocess.TimeoutExpired:
        print(f"  [WARN] +fetch 超时 (30s)")
        return ""
    except FileNotFoundError:
        print(f"  [WARN] +fetch 失败: 找不到 lark-cli 可执行文件 (路径: {lark_path})")
        return ""
    except Exception as e:
        print(f"  [WARN] +fetch 异常: {e}")
        return ""


def _count_links_in_content(content, link_type="trigger"):
    """统计文档内容中 trigger/jira 链接数量。
    link_type: "trigger" 匹配 saturnv 链接, "jira" 匹配 MONO- 链接
    """
    if link_type == "trigger":
        return len(re.findall(r'<a href="[^"]*saturnv[^"]*">', content))
    elif link_type == "jira":
        return len(re.findall(r'<a href="[^"]*">([A-Z][A-Z0-9]+-\d+)</a>', content))
    return 0


def run_post_write_check(doc_token, data):
    """写入飞书文档后，回读实际渲染内容进行验证。

    参数：
        doc_token: 飞书文档 token（从 docs +create 获取）
        data: gen_document 返回的 data（包含 all_results、safety_items 等）

    返回：issues 列表，每条为 {"level": "ERROR"|"WARN", "detail": str}
    """
    ensure_utf8_stdio()
    import sys
    print("\n=== 写入后回读检查 ===")
    issues = []

    # 1. 读取飞书文档
    content = _fetch_doc_content(doc_token)
    if not content:
        issues.append({"level": "ERROR", "detail": "无法读取飞书文档，跳过回读检查"})
        return issues
    print(f"  ✅ 成功读取文档 ({len(content)} 字符)")

    # 2. 检查标题是否存在
    has_title = '<title>' in content
    if not has_title:
        issues.append({"level": "WARN", "detail": "文档缺少 <title> 标签"})
    print(f"  [{'OK' if has_title else 'WARN'}] 标题: {'存在' if has_title else '缺失'}")

    # 3. 检查四个部分标题
    sections = ["一、总览", "二、安全类问题汇总", "三、TOP问题", "四、各车详情"]
    for sec in sections:
        if sec not in content:
            issues.append({"level": "ERROR", "detail": f"缺少章节: {sec}"})
            print(f"  [FAIL] 缺少章节: {sec}")
        else:
            print(f"  [PASS] 章节存在: {sec}")

    # 4. 检查总条数（正则边界：前不能是数字，避免"146条"误匹配"1146条"）
    total = data.get("total", {})
    total_all = total.get("all", 0)
    total_pattern = rf'(?<!\d){total_all}条'
    if re.search(total_pattern, content):
        print(f"  [PASS] 总条数 {total_all} 与文档一致")
    else:
        issues.append({"level": "ERROR", "detail": f"总条数 {total_all} 未在文档中找到"})
        print(f"  [FAIL] 总条数 {total_all} 未在文档中找到")

    # 5. 检查安全类 callout 数字（同样用正则边界）
    safety_count = len(data.get("safety_items", []))
    safety_str = f"安全类问题共{safety_count}条"
    safety_pattern = rf'安全类问题共(?<!\d){safety_count}条'
    if re.search(safety_pattern, content):
        print(f"  [PASS] 安全类问题 {safety_count} 条标注正确")
    else:
        issues.append({"level": "ERROR", "detail": f"安全类问题条数 {safety_count} 未在文档中找到"})
        print(f"  [FAIL] 安全类问题条数 {safety_count} 未在文档中找到")

    # 6. 检查 badcase 底色标记（安全类表）
    badcase_in_safety = sum(1 for item in data.get("safety_items", []) if item.get("is_badcase"))
    if badcase_in_safety > 0:
        if "底色标记重点" in content:
            print(f"  [PASS] 安全类表含底色标记重点 ({badcase_in_safety} 条 badcase)")
        else:
            issues.append({"level": "ERROR", "detail": f"安全类有 {badcase_in_safety} 条 badcase 但文档中未找到'底色标记重点'标注"})
            print(f"  [FAIL] 安全类表缺少底色标记重点标注")

    # 7. 检查 goodcase 汇总表
    goodcase_items = [x for x in data.get("all_results", []) if x.get("is_goodcase")]
    if goodcase_items:
        if "Goodcase" in content:
            print(f"  [PASS] goodcase 汇总表存在 ({len(goodcase_items)} 条)")
        else:
            issues.append({"level": "WARN", "detail": f"有 {len(goodcase_items)} 条 goodcase 但文档中未找到 Goodcase 汇总表"})
            print(f"  [WARN] goodcase 汇总表缺失")

    # 8. 检查超链接
    link_count = content.count('<a href=')
    if link_count > 0:
        print(f"  [PASS] 文档共 {link_count} 个超链接")
    else:
        issues.append({"level": "ERROR", "detail": "文档中没有任何超链接"})
        print(f"  [FAIL] 文档中没有任何超链接")

    # 9. 检查 trigger/jira 链接（总量下限 + 每条链接的显示名逐条出现在文档中）
    all_results = data.get("all_results", [])
    expected_trigger = sum(1 for x in all_results if x.get("trigger_url") and not x.get("jira_url"))
    expected_jira = sum(1 for x in all_results if x.get("jira_url"))
    actual_trigger = _count_links_in_content(content, "trigger")
    actual_jira = _count_links_in_content(content, "jira")

    def _link_display_name(item):
        """从数据中提取该条记录链接的显示名（与 gen_doc 的提取规则一致）。"""
        if item.get("jira_url"):
            m = re.search(r'([A-Z][A-Z0-9]+-[0-9]+)', str(item.get("jira", "") or ""))
            if m:
                return m.group(1)
            m = re.search(r'([A-Z][A-Z0-9]+-[0-9]+)', str(item["jira_url"]))
            return m.group(1) if m else ""
        if item.get("trigger_url"):
            text = str(item.get("trigger", "") or "").strip()
            if text:
                return text
            clean_url = re.sub(r'[?#].*$', '', str(item["trigger_url"]))
            m = re.search(r'/([^/]+)$', clean_url)
            if m:
                return m.group(1)
            m = re.search(r'itemId=([a-f0-9]+)', str(item["trigger_url"]))
            return m.group(1) if m else ""
        return ""

    missing_links = []
    for item in all_results:
        name = _link_display_name(item)
        if not name:
            continue
        if name not in content:
            missing_links.append("%s:Row%s %s" % (item["sheet"], item["row"], name))
    if missing_links:
        issues.append({"level": "ERROR", "detail": "%d 条记录的链接显示名未在文档中找到: %s%s" % (len(missing_links), missing_links[:5], " 等" if len(missing_links) > 5 else "")})
        print("  [FAIL] 链接显示名缺失 %d 条: %s" % (len(missing_links), missing_links[:5]))
    else:
        print("  [PASS] 链接显示名全部存在（期望 trigger %d / jira %d，实际 saturnv %d / jira %d）" % (expected_trigger, expected_jira, actual_trigger, actual_jira))

    total_links = content.count("<a href=")
    if total_links < expected_trigger + expected_jira:
        issues.append({"level": "ERROR", "detail": "链接总数不足: 文档 %d < 至少应含 %d" % (total_links, expected_trigger + expected_jira)})
        print("  [FAIL] 链接总数 %d < 期望下限 %d" % (total_links, expected_trigger + expected_jira))
    else:
        print("  [PASS] 链接总数 %d >= 期望下限 %d" % (total_links, expected_trigger + expected_jira))

    # 汇总
    print(f"\n  --- 回读检查完成 ---")
    if issues:
        errors = [x for x in issues if x['level'] == 'ERROR']
        warnings = [x for x in issues if x['level'] == 'WARN']
        print(f"  ERROR: {len(errors)}, WARN: {len(warnings)}")
        for issue in issues:
            print(f"  [{issue['level']}] {issue['detail']}")
    else:
        print(f"  全部检查通过，无问题")

    return issues
