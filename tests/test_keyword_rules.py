# -*- coding: utf-8 -*-
"""分类边界回归测试（v1.2.0 修复的 4 处 + 基础行为）。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from references.keyword_rules import classify, is_goodcase, is_badcase_bg, SAFETY_CATEGORIES


class TestClassify(unittest.TestCase):
    def test_case_insensitive_hmi(self):
        self.assertEqual(classify("HMI显示异常")[0], "HMI显示异常")
        self.assertEqual(classify("hmi显示异常")[0], "HMI显示异常")

    def test_case_insensitive_aeb(self):
        self.assertEqual(classify("巡航AEB触发")[0], "碰撞风险/安全接管")
        self.assertEqual(classify("巡航aeb触发")[0], "碰撞风险/安全接管")

    def test_not_walking_straight_is_centering(self):
        self.assertEqual(classify("车辆不走直线")[0], "不居中/骑线")

    def test_not_detour(self):
        self.assertEqual(classify("前方有障碍，未绕行")[0], "不绕行/跟慢车不变道")

    def test_non_efficiency_takeover_is_collision(self):
        self.assertEqual(classify("非效率接管")[0], "碰撞风险/安全接管")

    def test_efficiency_takeover_not_collision(self):
        self.assertEqual(classify("效率接管")[0], "停滞不前/停车不走")

    def test_secondary_tags_exclude_primary(self):
        primary, secondary = classify("路口压实线变道，同时打灯迟")
        self.assertEqual(primary, "压实线/实线变道")
        self.assertNotIn(primary, secondary)

    def test_unmatched_is_other(self):
        self.assertEqual(classify("完全无关的描述文字")[0], "其他")


class TestColors(unittest.TestCase):
    def test_rgb_goodcase(self):
        self.assertTrue(is_goodcase("描述", "rgb(179, 214, 0)"))

    def test_hex_badcase_uppercase(self):
        self.assertTrue(is_badcase_bg("#FF8800"))

    def test_rgb_badcase(self):
        self.assertTrue(is_badcase_bg("rgb(255, 136, 0)"))

    def test_safety_categories_constant(self):
        self.assertIn("碰撞风险/安全接管", SAFETY_CATEGORIES)
        self.assertIn("闯红黄灯", SAFETY_CATEGORIES)


if __name__ == "__main__":
    unittest.main()
