# -*- coding: utf-8 -*-
"""
路测跟车记录提炼汇总 Skill

安装后可直接 import 使用，无需自己生成脚本：

    from road_test_summary import process_stats, gen_document

    # Step 1: 飞书直读 + 统计分类
    stats = process_stats(
        token="<spreadsheet_token>",
        sheets="0801-CA056,0801-CA073",
        regions="0801-CA056:1,0801-CA073:1",
    )

    # Step 2: 生成文档 XML + 自检
    result = gen_document(stats=stats)
    if result["passed"]:
        # Step 3: 写入飞书文档
        # part1 = result["parts"]["part1"]
        # part2 = result["parts"]["part2"]
        # ...

命令行模式（兼容）：
    python scripts/process_data.py --token <token> --sheets "s1,s2" --regions "s1:1,s2:2"
    python scripts/gen_doc.py --stats stats_output.json
"""

import os
import sys

# 自动设置 sys.path，让 scripts 和 references 模块可被 import
_SKILL_DIR = os.path.dirname(os.path.abspath(__file__))
if _SKILL_DIR not in sys.path:
    sys.path.insert(0, _SKILL_DIR)

# 导入核心函数
from scripts.process_data import process_stats
from scripts.gen_doc import gen_document

__all__ = ["process_stats", "gen_document"]
