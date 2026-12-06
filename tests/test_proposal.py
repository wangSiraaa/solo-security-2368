# -*- coding: utf-8 -*-
"""提案语义版次与“换词形/改提案”判定测试。"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from festival_catalog.meeting_data import (revision_sem1_tr1,
                                          revision_sem1_tr2, revision_sem2)
from festival_catalog.proposal import (CHANGE_DISPLAY_ONLY,
                                       CHANGE_SUBSTANTIVE,
                                       DECISION_NEW_ROUND,
                                       DECISION_SAME_ROUND,
                                       ProposalRegistry, SemanticFrame,
                                       classify_revisions)


class SemanticFrameTests(unittest.TestCase):
    def test_qualifier_change_changes_hash(self):
        f1 = revision_sem1_tr1().frame
        f2 = revision_sem2().frame
        self.assertNotEqual(f1.content_hash, f2.content_hash)
        # 同一框架重复规范化，哈希稳定
        self.assertEqual(f1.content_hash, SemanticFrame(
            f1.motion_id, f1.action, f1.target, dict(f1.qualifiers)).content_hash)

    def test_key_order_does_not_affect_hash(self):
        a = SemanticFrame("M", "open", "x", {"a": "1", "b": "2"})
        b = SemanticFrame("M", "open", "x", {"b": "2", "a": "1"})
        self.assertEqual(a.content_hash, b.content_hash)


class ChangeClassificationTests(unittest.TestCase):
    def test_wording_polish_is_display_only(self):
        tr1 = revision_sem1_tr1()
        tr2 = revision_sem1_tr2()
        change = classify_revisions(tr1, tr2)
        self.assertEqual(change.kind, CHANGE_DISPLAY_ONLY)
        self.assertFalse(change.semantic_changed)
        self.assertEqual(change.changed_qualifiers, [])
        self.assertEqual(change.decision, DECISION_SAME_ROUND)
        self.assertEqual(tr1.semantic_rev, tr2.semantic_rev)
        self.assertEqual(tr1.content_hash, tr2.content_hash)
        self.assertNotEqual(tr1.translation_rev, tr2.translation_rev)

    def test_qualifier_amendment_is_substantive(self):
        sem1 = revision_sem1_tr1()
        sem2 = revision_sem2()
        change = classify_revisions(sem1, sem2)
        self.assertEqual(change.kind, CHANGE_SUBSTANTIVE)
        self.assertTrue(change.semantic_changed)
        self.assertEqual(change.decision, DECISION_NEW_ROUND)
        self.assertEqual(change.old_semantic_rev, "sem-1")
        self.assertEqual(change.new_semantic_rev, "sem-2")
        keys = {(q.key, q.old, q.new) for q in change.changed_qualifiers}
        self.assertIn(("theme", "heritage", "heritage_and_craft"), keys)
        self.assertNotEqual(sem1.content_hash, sem2.content_hash)

    def test_cannot_compare_different_motions(self):
        a = revision_sem1_tr1()
        b = revision_sem2()
        b.motion_id = "MOT-OTHER"
        with self.assertRaises(ValueError):
            classify_revisions(a, b)


class ProposalRegistryTests(unittest.TestCase):
    def test_registry_keeps_versions_and_classifies_latest(self):
        registry = ProposalRegistry()
        registry.add(revision_sem1_tr1())
        registry.add(revision_sem2())
        self.assertEqual(len(registry.revisions("MOT-2368-HERITAGE")), 2)
        self.assertEqual(registry.latest("MOT-2368-HERITAGE").semantic_rev, "sem-2")
        self.assertEqual(registry.get("MOT-2368-HERITAGE", "sem-1").translation_rev,
                         "tr-1")
        change = registry.classify_latest_change("MOT-2368-HERITAGE")
        self.assertIsNotNone(change)
        self.assertEqual(change.kind, CHANGE_SUBSTANTIVE)

    def test_registry_with_single_revision_has_no_change(self):
        registry = ProposalRegistry()
        registry.add(revision_sem1_tr1())
        self.assertIsNone(registry.classify_latest_change("MOT-2368-HERITAGE"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
