# -*- coding: utf-8 -*-
"""端到端场景测试：直接运行 meeting_rehearsal.main() 这一可执行规格。

覆盖：旧工作树拒收复现 → 修复后交接 → 两地区旧机实际读案 →
议程签录/回执 → 开会签到出票 → R1 首票 → 限定语补译判定 →
新轮次 R2 重新读案表决 → 匿名查询隐私 → 三个保留行走。
"""

import contextlib
import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import meeting_rehearsal as rehearsal


class CouncilEndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.buffer = io.StringIO()
        with contextlib.redirect_stdout(cls.buffer):
            cls.exit_code = rehearsal.main()
        cls.output = cls.buffer.getvalue()

    def test_rehearsal_completes_successfully(self):
        self.assertEqual(self.exit_code, 0,
                         f"排演主流程返回非零：\n{self.output[-4000:]}")

    def test_legacy_rejection_reproduced_and_fixed_case_passes(self):
        self.assertIn("复现到开场拒收：是", self.output)
        self.assertIn("修复后主树同一随仓用例：exit=0", self.output)

    def test_two_regional_old_devices_actually_read_same_motion(self):
        self.assertIn("نفتتح اليوم معرضين تراثيين بحضوركم", self.output)
        self.assertIn("Сегодня мы открываем 2 наследные выставки", self.output)
        self.assertIn("复数类=two", self.output)
        self.assertIn("复数类=few", self.output)

    def test_reading_records_carry_required_elements(self):
        self.assertIn("实体提案", self.output)  # 结论行提及；记录字段由单测核验
        self.assertIn("语义版次 sem-1 / 译文版次 tr-1", self.output)
        self.assertIn("展示依据：locale=ar-AE 回退链=['ar-AE', 'ar', 'en']",
                      self.output)
        self.assertIn("出现补译 SUP-20261128-02（substantive）", self.output)
        self.assertIn("未陪同场次签回执被拒", self.output)

    def test_new_round_strategy_tally_and_no_double_count(self):
        self.assertIn("决策：采用题面第二路", self.output)
        self.assertIn("R1 封存：counts={'for': 1, 'against': 0, 'abstain': 0}",
                      self.output)
        self.assertIn("R2 计票：{'for': 2, 'against': 1, 'abstain': 0}",
                      self.output)
        self.assertIn("旧回执跨语义版次投票被拒", self.output)
        self.assertIn("R2 重复投票被拒", self.output)

    def test_anonymous_queries_do_not_leak_holders(self):
        self.assertIn("BN-9999", self.output)
        for secret in ("member-chen", "member-haddad", "member-volkov"):
            self.assertNotIn(secret, self.output)

    def test_three_preserved_walks_run(self):
        self.assertIn("保留例 A：同一票号 BN-0001 首次获准发言", self.output)
        self.assertIn("BN-0001 首次获准发言/表决", self.output)
        self.assertIn("保留例 B：仅换展示语义", self.output)
        self.assertIn("kind=display_only", self.output)
        self.assertIn("保留例 C：仅改委托有效期", self.output)
        self.assertIn("窗口内票计入委托席 BN-0101", self.output)
        self.assertIn("窄窗口", self.output)


if __name__ == "__main__":
    unittest.main(verbosity=2)
