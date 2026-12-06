# -*- coding: utf-8 -*-
"""用 Git 分出的工作树留住旧版，并由随仓用例复现开场拒收。

本测试：
  1. 确认 ``.worktrees/legacy`` 工作树存在且停在 legacy/2368-original
     （初始任务材料提交 37702af），其 client.py 仍保留 ``now >= unveil``
     的旧闸门；
  2. 在旧工作树中运行随仓用例 known_issues/arrival.py，断言它确实在
     “开场当点首次获准接收”处失败并抛出旧拒收信息；
  3. 在修复后的主树运行同一用例，断言两条交接用例全部通过。

若工作树不存在（例如只拷贝了主工作树），本模块跳过并给出恢复命令。
"""

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEGACY_WT = ROOT / ".worktrees" / "legacy"
OLD_MARKER = "已到/超过揭幕时刻的分支必须走揭幕流程接入"
OLD_INSTALL_GATE = (
    'if now >= datetime.fromisoformat(payload["unveil_at"]):\n'
    '            raise CatalogError("已到/超过揭幕时刻的分支必须走揭幕流程接入")')
NEW_GATE = "if now > unveil_at:"
NEW_MARKER = "已过揭幕时刻"


@unittest.skipUnless((LEGACY_WT / "known_issues" / "arrival.py").exists(),
                      "缺少 Git 旧版工作树 .worktrees/legacy；"
                      "可执行 git worktree add .worktrees/legacy legacy/2368-original")
class LegacyWorktreeReproTests(unittest.TestCase):
    def test_worktree_holds_original_buggy_gate(self):
        old_client = (LEGACY_WT / "festival_catalog" / "client.py").read_text(
            encoding="utf-8")
        self.assertIn(OLD_INSTALL_GATE, old_client,
                      "旧工作树应保留修复前 install_branch 的边界误拒闸门")
        main_client = (ROOT / "festival_catalog" / "client.py").read_text(
            encoding="utf-8")
        self.assertIn(NEW_GATE, main_client,
                      "主树应包含修复后的闸门（now > unveil，放行开场当刻）")
        self.assertIn(NEW_MARKER, main_client)
        self.assertNotIn(OLD_MARKER, main_client,
                         "主树不应再保留旧的开场拒收文案")
        branch = subprocess.run(
            ["git", "-C", str(LEGACY_WT), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(branch, "legacy/2368-original")

    def test_old_worktree_case_reproduces_opening_rejection(self):
        proc = subprocess.run(
            [sys.executable, str(LEGACY_WT / "known_issues" / "arrival.py")],
            cwd=str(LEGACY_WT), capture_output=True, text=True)
        blob = proc.stdout + proc.stderr
        self.assertNotEqual(proc.returncode, 0,
                            "旧版随仓用例应当失败以复现拒收")
        self.assertIn("test_handover_at_opening", blob)
        self.assertIn(OLD_MARKER, blob)

    def test_main_tree_case_passes_after_fix(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "known_issues" / "arrival.py")],
            cwd=str(ROOT), capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0,
                         f"修复后主树交接用例应全部通过：\n{proc.stderr}")
        # unittest 的进度与 OK 写在 stderr
        self.assertIn("OK", proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
