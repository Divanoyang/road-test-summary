# -*- coding: utf-8 -*-
"""区域标记检测逻辑。

核心设计：
- auto_detect_regions: 同时检查 A列、B列、C列是否含区域关键词
- 标记行识别：A列或B列含"城区"/"高速"/"高架"/"快速路"等关键词
  - C列有描述时，该行既是标记行也是数据行（标记从该行开始生效）
  - C列为空时，该行是纯标记行
- 区域归一化：快速路→城区，高架→高速
- 标记行之后的数据行归属该区域，直到下一个标记行
- 无标记行时需询问用户，不默认城区
"""


def get_region(row, regions):
    """根据行号获取区域。行号不在任何区间内时返回 None，不兜底。"""
    for start, end, rtype in regions:
        if start <= row <= end:
            return rtype
    return None

# 区域关键词 → 归一化类型
# 快速路当作城区，高架当作高速
MARKER_MAP = {
    "城区": "城区",
    "高速": "高速",
    "高架": "高速",
    "快速路": "城区",
    "快速": "城区",
    "城市": "城区",
    "市区": "城区",
    "高架路": "高速",
}

# 按长度排序，优先匹配长词（如"快速路"优先于"快速"，"高架路"优先于"高架"）
# 高架相关词优先级高于快速路（"高架/快速路"这种写法应归为高速）
SORTED_MARKERS = sorted(MARKER_MAP.keys(), key=lambda x: (MARKER_MAP[x] != "高速", -len(x)))
# 高架路 > 高架 > 高速 > 快速路 > 快速 > 城区 > 城市 > 市区


def _detect_region_in_text(text):
    """检查文本中是否包含区域关键词，返回归一化类型或 None。"""
    if not text:
        return None
    text = str(text).strip()
    for marker in SORTED_MARKERS:
        if marker in text:
            return MARKER_MAP[marker]
    return None

def auto_detect_regions(raw_rows):
    """从原始行（含标记行）自动检测区域。

    标记行识别规则（外包填写不规范，需兼容多种写法）：
    1. 仅检查 A列（region_marker）、B列（time）是否含区域关键词
       C列不做检测——问题描述中可能包含"城区路口右转"等文字，不是区域标记
    2. 如果 A列或B列含区域关键词：
       - 该行是标记行，区域从该行开始生效
       - 即使 C列有描述内容，该行既是标记行也是数据行（计入该区域）
    3. 区域归一化：快速路→城区，高架→高速
    4. 标记行之后的数据行归属该标记行的区域，直到下一个标记行

    raw_rows: [(row, time, desc, ...), ...] 或含 region_marker 字段的 dict

    返回值：
    - [(start, end, type), ...] — 正常检测到标记行
    - [] — 无标记行，需询问用户确认区域类型
    - None — 第一个标记行之前有数据，无法确定区域，需询问用户
    """
    if not raw_rows:
        return []

    markers = []
    for rec in raw_rows:
        # 支持 (dict_with_region_marker, row_num, time, desc) 和 (row_num, time, desc) 两种格式
        if isinstance(rec[0], dict):
            region_marker = rec[0].get("region_marker", "")
            row = rec[1]
            time_str = str(rec[2]).strip() if len(rec) > 2 and rec[2] else ""
            desc = str(rec[3]).strip() if len(rec) > 3 and rec[3] else ""
        else:
            row = rec[0]
            region_marker = ""
            time_str = str(rec[1]).strip() if len(rec) > 1 and rec[1] else ""
            desc = str(rec[2]).strip() if len(rec) > 2 and rec[2] else ""

        # 仅检查 A列（region_marker）和 B列（time）是否含区域关键词
        # C列不做区域检测——问题描述中可能包含"城区路口右转"等，不是区域标记
        ab_detected = _detect_region_in_text(region_marker) or _detect_region_in_text(time_str)

        if ab_detected:
            # A列或B列含区域关键词 → 标记行（无论C列是否有描述）
            # 该行既是标记行也是数据行
            markers.append((row, ab_detected))

    if not markers:
        return []  # 无标记行，需询问用户

    markers.sort(key=lambda x: x[0])
    # first_row 和 last_row 从 raw_rows 提取
    first_row = raw_rows[0][1] if isinstance(raw_rows[0][0], dict) else raw_rows[0][0]
    last_row = raw_rows[-1][1] if isinstance(raw_rows[-1][0], dict) else raw_rows[-1][0]

    # 第一个标记行之前有数据 → 无法自动确定区域，返回 None 让上层询问用户
    if markers[0][0] > first_row:
        print(f"  ⚠️ 第一个标记行(Row{markers[0][0]})之前有数据(Row{first_row}~Row{markers[0][0]-1})，无法确定区域，请手动确认")
        return None

    regions = []
    for i in range(len(markers)):
        start = markers[i][0]
        rtype = markers[i][1]
        end = markers[i + 1][0] - 1 if i + 1 < len(markers) else last_row
        if start <= end:
            regions.append((start, end, rtype))
    return regions


def prompt_user_for_region(name, data):
    """无标记行时交互式询问用户区域类型。
    非交互环境（无 TTY）下直接返回 None，并打印告警。

    返回 regions 列表，或 None（用户选择跳过 / 非交互环境）。
    """
    import sys
    # 非交互环境下不挂起，直接返回 None
    if not sys.stdin.isatty():
        print(f"⚠️ {name}: 非交互环境，跳过交互式询问。"
              f"请通过 --regions 参数显式指定区域类型，格式: {name}:1/2/3")
        return None

    print(f"\n⚠️ {name}: 未找到区域标记行，请确认该 sheet 的区域类型")
    print(f"  1) 全部城区")
    print(f"  2) 全部高速")
    print(f"  3) 混合路段（需手动指定区间）")
    try:
        choice = input(f"请输入选项 (1/2/3)，或直接跳过此 sheet (回车): ").strip()
    except EOFError:
        choice = ""

    first_row = data[0][1] if isinstance(data[0][0], dict) else data[0][0]
    last_row = data[-1][1] if isinstance(data[-1][0], dict) else data[-1][0]

    if choice == "1":
        return [(first_row, last_row, "城区")]
    elif choice == "2":
        return [(first_row, last_row, "高速")]
    elif choice == "3":
        print(f"  请手动输入区域区间，格式: start-end:类型,...（如 18-40:城区,41-80:高速）")
        try:
            manual = input(f"  区间: ").strip()
            regions = []
            for seg in manual.split(","):
                se, rt = seg.strip().split(":")
                s, e = map(int, se.split("-"))
                regions.append((s, e, rt))
            return regions
        except (EOFError, ValueError):
            print(f"  输入格式错误，跳过此 sheet")
            return None
    else:
        print(f"  跳过 {name}")
        return None
