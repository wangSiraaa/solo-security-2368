# -*- coding: utf-8 -*-
"""议程台读案记录签名/哈希链、陪同确认规则与回执核验测试。"""

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from festival_catalog.agenda import (AgendaDesk, AgendaError,
                                     ConfirmationReceipt, ReadingRecord)
from festival_catalog.client import ResolveResult
from festival_catalog.meeting_data import (MEETING_ID, MOTION_ID,
                                           revision_sem1_tr1)
from festival_catalog.signing import DeskSigner

AT = datetime.fromisoformat("2026-11-28T10:03:00+04:00")


def make_result(text: str = "نفتتح اليوم معرضين تراثيين بحضوركم",
                locale: str = "ar-AE") -> ResolveResult:
    return ResolveResult(
        text=text, provenance="branch", key="motion.heritage_opening",
        locale=locale, n=2, rtl=True,
        trace=["揭幕分支已原子替换受限桩"],
        chosen_variant={"locales": ["ar-AE"], "plural": "two",
                        "rtl": True, "text": text},
        font_name="ar-legacy-font")


class ReadingLedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.desk = AgendaDesk("desk-test-key",
                               ledger_path=self.dir / "readings.jsonl",
                               receipts_path=self.dir / "receipts.jsonl")
        self.rev = revision_sem1_tr1()

    def tearDown(self):
        self.tmp.cleanup()

    def record(self, **overrides):
        kwargs = dict(meeting_id=MEETING_ID, section="§2 首读",
                      revision=self.rev, result=make_result(),
                      requested_locale="ar-AE", created_at=AT,
                      reader_ballot="BN-0002", accompanied=True,
                      attendant_id="CLK-01")
        kwargs.update(overrides)
        return self.desk.record_reading(**kwargs)

    def test_signed_records_form_verifiable_chain(self):
        r1 = self.record(record_id="READ-1")
        r2 = self.record(record_id="READ-2", reader_ballot="BN-0003",
                         result=make_result(
                             "Сегодня мы открываем 2 наследные выставки "
                             "в вашем присутствии", "ru-RU"),
                         requested_locale="ru-RU")
        self.assertTrue(self.desk.ledger.verify_record(r1))
        self.assertTrue(self.desk.ledger.verify_record(r2))
        ok, errors = self.desk.verify_books()
        self.assertTrue(ok, errors)
        self.assertEqual(r2.prev_hash, r1.record_hash)
        # 记录包含题面要求的四类要素
        body = r1.to_dict()
        self.assertEqual(body["motion_id"], MOTION_ID)          # 实体提案
        self.assertEqual(body["semantic_rev"], "sem-1")        # 语义版次
        self.assertIn("ar-AE", body["display"]["chain"])       # 语言展示依据
        self.assertEqual(body["display"]["plural_category"], "two")
        self.assertEqual(body["display"]["provenance"], "branch")

    def test_tampered_record_is_detected(self):
        record = self.record()
        record.display["text"] = "被改写的译文"
        self.assertFalse(self.desk.ledger.verify_record(record))
        ok, errors = self.desk.verify_books()
        self.assertFalse(ok)
        self.assertTrue(any("签名或内容核验失败" in e for e in errors))

    def test_bad_signature_key_fails_verification(self):
        record = self.record()
        other = AgendaDesk("a-different-desk-key")
        self.assertFalse(other.ledger.verify_record(record))

    def test_accompanied_requires_attendant(self):
        with self.assertRaises(AgendaError):
            self.desk.record_reading(
                meeting_id=MEETING_ID, section="§x", revision=self.rev,
                result=make_result(), requested_locale="ar-AE",
                created_at=AT, accompanied=True, attendant_id=None)

    def test_unaccompanied_record_cannot_issue_receipt(self):
        record = self.record(accompanied=False, attendant_id=None,
                             reader_ballot=None)
        self.assertFalse(record.accompanied)
        with self.assertRaises(AgendaError):
            self.desk.confirm(record, ballot_no="BN-0002", round_id="R1", at=AT)

    def test_receipt_binds_ballot_and_scope_and_verifies(self):
        record = self.record()
        receipt = self.desk.confirm(record, ballot_no="BN-0002",
                                    round_id="R1", at=AT,
                                    receipt_id="RCP-1")
        self.assertTrue(self.desk.receipts.verify(receipt))
        self.assertEqual(receipt.motion_id, MOTION_ID)
        self.assertEqual(receipt.semantic_rev, "sem-1")
        self.assertTrue(receipt.scope_matches(
            meeting_id=MEETING_ID, round_id="R1",
            motion_id=MOTION_ID, semantic_rev="sem-1"))
        self.assertFalse(receipt.scope_matches(
            meeting_id=MEETING_ID, round_id="R2",
            motion_id=MOTION_ID, semantic_rev="sem-2"))
        # 记录绑定了别的票号时不能向该票签发
        other_record = self.record(record_id="READ-9", reader_ballot="BN-0003")
        with self.assertRaises(AgendaError):
            self.desk.confirm(other_record, ballot_no="BN-0002",
                              round_id="R1", at=AT)

    def test_ledger_and_receipts_persist_and_reload(self):
        record = self.record()
        receipt = self.desk.confirm(record, ballot_no="BN-0002",
                                    round_id="R1", at=AT,
                                    receipt_id="RCP-PERSIST")
        # JSONL 确实落盘且每行是完整记录
        lines = (self.dir / "readings.jsonl").read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0])["record_id"], record.record_id)

        reloaded = AgendaDesk("desk-test-key",
                             ledger_path=self.dir / "readings.jsonl",
                             receipts_path=self.dir / "receipts.jsonl")
        ok, errors = reloaded.verify_books()
        self.assertTrue(ok, errors)
        self.assertIsNotNone(reloaded.receipts.get("RCP-PERSIST"))
        self.assertTrue(reloaded.receipts.verify(reloaded.receipts.get("RCP-PERSIST")))
        self.assertEqual(
            reloaded.receipts.for_scope(
                ballot_no="BN-0002", meeting_id=MEETING_ID, round_id="R1",
                motion_id=MOTION_ID, semantic_rev="sem-1").receipt_id,
            "RCP-PERSIST")


class ReceiptForgeryTests(unittest.TestCase):
    def test_forged_receipt_object_fails_signature(self):
        desk = AgendaDesk("desk-key")
        receipt = ConfirmationReceipt(
            receipt_id="RCP-FAKE", record_id="READ-X", meeting_id=MEETING_ID,
            round_id="R1", motion_id=MOTION_ID, semantic_rev="sem-1",
            translation_rev="tr-1", ballot_no="BN-0001",
            issued_at=AT.isoformat(), signature="deadbeef")
        self.assertFalse(desk.receipts.verify(receipt))


if __name__ == "__main__":
    unittest.main(verbosity=2)
