# -*- coding: utf-8 -*-
"""合法交接修复的随仓回归：开场当点首次获准接收必须成功。

与 known_issues/arrival.py 同一契约，但纳入 tests 包统一运行；
旧版（含 ``now >= unveil_at`` 误拒）保留在 Git 工作树
``.worktrees/legacy`` 的 legacy/2368-original 分支上，由
test_legacy_worktree_repro.py 复现当时的拒收。
"""

import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from festival_catalog import seal
from festival_catalog.catalog import CatalogError, build_public_package
from festival_catalog.client import Resolver, Store
from festival_catalog.demo_data import (CATALOG_ID, KEY_ID, OPAQUE_ID,
                                        UNVEIL_AT, legacy_arabic)
from festival_catalog.devices import Font
from rehearsal import AFTER, BEFORE, UNVEIL, build_tokens


class ApprovedArrivalContractTests(unittest.TestCase):
    def _terminal(self, receive_at):
        package, _token_v2, compatible_token, key = build_tokens()
        directory = tempfile.mkdtemp(prefix="arrival-regression-")
        store = Store(str(Path(directory) / "terminal"))
        store.install_public(package)
        store.attach_legacy(legacy_arabic())
        store.handover_key(KEY_ID, key)
        # 修复点：receive_at == UNVEIL（会议开场当点）不再被边界条件误拒
        payload = store.install_branch(
            compatible_token, supported_schema=1, now=receive_at)
        self.assertEqual(payload["schema_version"], 1)
        store.activate_at_unveil(now=AFTER)
        result = Resolver(
            store, Font("ar-legacy-font", {"arabic", "latin"})
        ).resolve(OPAQUE_ID, "ar-AE", 2, now=AFTER)
        self.assertEqual(result.provenance, "branch")
        self.assertIn("معرضين", result.text)
        return store

    def test_advance_handover_before_opening(self):
        self._terminal(BEFORE)

    def test_handover_exactly_at_opening_point(self):
        # 题面核心：旧设备在会议开场当点首次获准接收
        self._terminal(UNVEIL)

    def test_handover_at_opening_then_read_at_opening(self):
        # 当点交接、当点激活（now == unveil 的激活闸门本就是 >=）
        package, _, compatible_token, key = build_tokens()
        directory = tempfile.mkdtemp(prefix="arrival-boundary-")
        store = Store(str(Path(directory) / "terminal"))
        store.install_public(package)
        store.attach_legacy(legacy_arabic())
        store.handover_key(KEY_ID, key)
        store.install_branch(compatible_token, supported_schema=1, now=UNVEIL)
        activated = store.activate_at_unveil(now=UNVEIL)
        self.assertEqual(activated, [OPAQUE_ID])
        result = Resolver(
            store, Font("ar-legacy-font", {"arabic", "latin"})
        ).resolve(OPAQUE_ID, "ar-AE", 2, now=UNVEIL)
        self.assertEqual(result.provenance, "branch")

    def test_late_handover_after_unveil_still_rejected(self):
        # 修复只放开“揭幕当刻”的合法交接；严格迟到仍拒绝
        package, _, compatible_token, key = build_tokens()
        directory = tempfile.mkdtemp(prefix="arrival-late-")
        store = Store(str(Path(directory) / "terminal"))
        store.install_public(package)
        store.attach_legacy(legacy_arabic())
        store.handover_key(KEY_ID, key)
        late = UNVEIL + timedelta(minutes=1)
        with self.assertRaises(CatalogError) as ctx:
            store.install_branch(compatible_token, supported_schema=1, now=late)
        self.assertIn("已过揭幕时刻", str(ctx.exception))

    def test_schema_gate_and_key_gate_unchanged(self):
        # 模式闸门：schema v2 不得接入 v1 旧机
        from festival_catalog.demo_data import ALL_ENTRIES
        package, token_v2, token_v1, key = build_tokens()
        directory = tempfile.mkdtemp(prefix="arrival-gates-")
        store = Store(str(Path(directory) / "terminal"))
        store.install_public(package)
        store.attach_legacy(legacy_arabic())
        store.handover_key(KEY_ID, key)
        with self.assertRaises(CatalogError):
            store.install_branch(token_v2, supported_schema=1, now=BEFORE)
        # 无密钥终端：同一合法 v1 令牌也匹配不上，接入被拒、状态不变
        other = Store(str(Path(directory) / "other"))
        other.install_public(build_public_package(
            ALL_ENTRIES, catalog_id=CATALOG_ID))
        other.attach_legacy(legacy_arabic())
        with self.assertRaises(CatalogError):
            other.install_branch(token_v1, supported_schema=1, now=BEFORE)
        self.assertEqual(other.state["branches"], {})


if __name__ == "__main__":
    unittest.main(verbosity=2)
