# -*- coding: utf-8 -*-
"""席位簿（匿名票号/委托期/席次/出票入口）与轮次计票测试。"""

import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from festival_catalog import seal
from festival_catalog.council import CouncilWorld
from festival_catalog.demo_data import legacy_arabic, legacy_russian
from festival_catalog.election import (CHOICE_AGAINST, CHOICE_FOR,
                                       DuplicateVote, InvalidBallot,
                                       RoundClosed, ScopeMismatch, VoteScope)
from festival_catalog.meeting_data import (AMEND_AT, CHECKIN_AT, MEETING_ID,
                                           MOTION_ID, OPEN_AT, R1_OPEN_AT,
                                           READ1_AT, READ2_AT, VOTE1_AT,
                                           VOTE2_AT, revision_sem1_tr1,
                                           revision_sem2)
from festival_catalog.seatbook import (BallotTicket, DelegationError,
                                       MeetingNotOpen, SeatRegister,
                                       TicketError)
from festival_catalog.signing import DeskSigner

T_OPEN = datetime.fromisoformat(OPEN_AT)
T_CK = datetime.fromisoformat(CHECKIN_AT)
T_READ1 = datetime.fromisoformat(READ1_AT)
T_R1OPEN = datetime.fromisoformat(R1_OPEN_AT)
T_VOTE1 = datetime.fromisoformat(VOTE1_AT)
T_AMEND = datetime.fromisoformat(AMEND_AT)
T_READ2 = datetime.fromisoformat(READ2_AT)
T_VOTE2 = datetime.fromisoformat(VOTE2_AT)


class SeatRegisterEntryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.register = SeatRegister(path=str(Path(self.tmp.name) / "seat.json"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_anonymous_status_hides_holder(self):
        b = self.register.add_seat("A-01", "member-secret-zhang",
                                    ballot_no="BN-0001")
        status = self.register.public_status(b)
        blob = json.dumps(status, ensure_ascii=False)
        self.assertIn("BN-0001", blob)
        self.assertIn("A-01", blob)          # 席次可见
        self.assertNotIn("member-secret-zhang", blob)
        self.assertNotIn("member_id", blob)
        self.assertTrue(status["valid"])
        # 簿内授权侧仍可对照持有人
        self.assertEqual(self.register.member_of(b), "member-secret-zhang")

    def test_unknown_ballot_invalid(self):
        status = self.register.public_status("BN-NOPE")
        self.assertFalse(status["known"])
        self.assertFalse(status["valid"])

    def test_check_in_requires_open_meeting(self):
        b = self.register.add_seat("A-01", "m1", ballot_no="BN-1")
        with self.assertRaises(MeetingNotOpen):
            self.register.check_in(b, MEETING_ID, T_CK)

    def test_check_in_before_opening_rejected(self):
        b = self.register.add_seat("A-01", "m1", ballot_no="BN-1")
        self.register.open_meeting(MEETING_ID, T_OPEN)
        early = datetime.fromisoformat("2026-11-28T09:59:00+04:00")
        with self.assertRaises(TicketError):
            self.register.check_in(b, MEETING_ID, early)

    def test_open_and_checkin_issues_verifiable_ticket_once(self):
        b = self.register.add_seat("A-01", "m1", ballot_no="BN-1")
        self.register.open_meeting(MEETING_ID, T_OPEN)
        ticket = self.register.check_in(b, MEETING_ID, T_CK,
                                        ticket_id="TKT-1")
        self.assertEqual(ticket.ticket_id, "TKT-1")
        self.assertTrue(self.register.verify_ticket(ticket))
        # 重复签到返回同一张票，不重复出票
        again = self.register.check_in(b, MEETING_ID, T_CK)
        self.assertIs(again, ticket)

    def test_forged_ticket_fails_verification(self):
        b = self.register.add_seat("A-01", "m1", ballot_no="BN-1")
        self.register.open_meeting(MEETING_ID, T_OPEN)
        self.register.check_in(b, MEETING_ID, T_CK)
        forged = BallotTicket(
            ticket_id="TKT-FAKE", ballot_no=b, seat_no="A-01",
            meeting_id=MEETING_ID, issued_at=CHECKIN_AT,
            signature=DeskSigner("other-key").sign("x"))
        self.assertFalse(self.register.verify_ticket(forged))

    def test_delegation_window_rules(self):
        g = self.register.add_seat("D-01", "g", ballot_no="BN-G")
        d = self.register.add_seat("D-02", "d", ballot_no="BN-D")
        with self.assertRaises(DelegationError):
            self.register.add_delegation(g, g, valid_from=T_OPEN,
                                         valid_until=T_VOTE1)
        with self.assertRaises(DelegationError):
            self.register.add_delegation(g, d, valid_from=T_VOTE1,
                                         valid_until=T_OPEN)
        # 宽窗口覆盖投票时刻
        self.register.add_delegation(
            g, d, valid_from=T_OPEN,
            valid_until=datetime.fromisoformat("2026-11-28T11:00:00+04:00"),
            delegation_id="DLG-1")
        self.assertIsNotNone(self.register.active_delegation_for(g, T_VOTE1))

    def test_delegation_window_upper_bound_is_exclusive(self):
        # 独立账簿，只设一条 [10:00, 10:08) 委托：恰在上界 10:08 失效
        register = SeatRegister(
            path=str(Path(self.tmp.name) / "seat-boundary.json"))
        g = register.add_seat("D-01", "g", ballot_no="BN-G")
        d = register.add_seat("D-02", "d", ballot_no="BN-D")
        end = datetime.fromisoformat("2026-11-28T10:08:00+04:00")
        register.add_delegation(g, d, valid_from=T_OPEN, valid_until=end,
                                delegation_id="DLG-2")
        self.assertEqual(
            register.active_delegation_for(g, T_READ1).delegation_id, "DLG-2")
        self.assertIsNone(register.active_delegation_for(g, T_VOTE1))

    def test_register_persistence_roundtrip_keeps_privacy_boundary(self):
        b = self.register.add_seat("A-01", "member-private", ballot_no="BN-7")
        self.register.open_meeting(MEETING_ID, T_OPEN)
        self.register.check_in(b, MEETING_ID, T_CK)
        reloaded = SeatRegister(path=str(Path(self.tmp.name) / "seat.json"))
        self.assertTrue(reloaded.verify_ticket(
            reloaded.ticket_for(b, MEETING_ID)))
        status = reloaded.public_status(b)
        self.assertNotIn("member-private", json.dumps(status, ensure_ascii=False))
        self.assertEqual(reloaded.member_of(b), "member-private")


class ElectionScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.world = CouncilWorld(self.tmp.name)
        self.world.set_handover_key(seal.new_key())
        self.b1 = "BN-0001"
        self.world.add_terminal(
            ballot_no=self.b1, seat_no="A-01", member_id="member-chen",
            locale="en", font_tags={"latin"}, supported_schema=2,
            legacy_catalog=legacy_arabic(), font_name="en-full")
        self.world.open_meeting(T_OPEN)
        self.ticket = self.world.check_in(self.b1, T_CK, ticket_id="TKT-B1")
        self.rev1 = revision_sem1_tr1(schema=2)
        self.world.distribute(self.b1, self.rev1, now=T_OPEN, schema_override=2)
        self.world.activate(self.b1, now=T_READ1)
        self.world.election.open_round(
            VoteScope(MEETING_ID, "R1", MOTION_ID, "sem-1"), opened_at=T_R1OPEN)
        self.outcome = self.world.read_and_confirm(
            self.b1, self.rev1, section="§首读", at=T_READ1, round_id="R1",
            n=2, receipt_id="RCP-B1-R1")

    def tearDown(self):
        self.tmp.cleanup()

    def cast_r1(self, choice=CHOICE_FOR, receipt=None, at=T_VOTE1,
                ticket=None, **kw):
        return self.world.cast(
            self.b1, ticket or self.ticket, choice,
            receipt or self.outcome.receipt, at, round_id="R1", **kw)

    def test_happy_path_counts_and_chain_verifies(self):
        vote = self.cast_r1(vote_id="V-1")
        tally = self.world.election.tally("R1")
        self.assertEqual(tally["counts"][CHOICE_FOR], 1)
        self.assertTrue(tally["chain_ok"])
        self.assertEqual(tally["ballots"], {self.b1: CHOICE_FOR})
        self.assertEqual(vote.counted_ballot, self.b1)
        status = self.world.query_ballot(self.b1, at=T_VOTE1)
        self.assertTrue(status["rounds"][0]["voted"])
        self.assertNotIn("member-chen", json.dumps(status, ensure_ascii=False))

    def test_duplicate_vote_rejected_and_not_double_counted(self):
        self.cast_r1(vote_id="V-1")
        with self.assertRaises(DuplicateVote):
            self.cast_r1(vote_id="V-2")
        tally = self.world.election.tally("R1")
        self.assertEqual(tally["total_cast"], 1)
        self.assertEqual(tally["counts"][CHOICE_FOR], 1)

    def test_invalid_choice_rejected(self):
        with self.assertRaises(Exception):
            self.cast_r1(choice="maybe")

    def test_forged_ticket_rejected(self):
        forged = BallotTicket("TKT-X", self.b1, "A-01", MEETING_ID,
                              CHECKIN_AT, "0" * 64)
        with self.assertRaises(InvalidBallot):
            self.cast_r1(ticket=forged)

    def test_receipt_scope_must_match_round_semantic_version(self):
        # R2 是 sem-2 轮次；sem-1 回执不得为其背书
        rev2 = revision_sem2()
        self.world.distribute(self.b1, rev2, now=T_AMEND, schema_override=2,
                              replace=True)
        self.world.activate(self.b1, now=T_READ2)
        self.world.election.open_round(
            VoteScope(MEETING_ID, "R2", MOTION_ID, "sem-2"), opened_at=T_AMEND)
        with self.assertRaises(ScopeMismatch):
            self.world.cast(self.b1, self.ticket, CHOICE_FOR,
                             self.outcome.receipt, T_VOTE2, round_id="R2")
        # 用 sem-2 重新陪读取得的回执可以投 R2
        outcome2 = self.world.read_and_confirm(
            self.b1, rev2, section="§补译", at=T_READ2, round_id="R2", n=2,
            receipt_id="RCP-B1-R2")
        self.world.cast(self.b1, self.ticket, CHOICE_FOR, outcome2.receipt,
                        T_VOTE2, round_id="R2", vote_id="V-R2")
        self.assertEqual(self.world.election.tally("R2")["counts"][CHOICE_FOR], 1)
        # R1 结果不受 R2 影响：同票号两轮各一票，不是重复计入
        self.assertEqual(self.world.election.tally("R1")["total_cast"], 0)
        self.cast_r1(vote_id="V-R1")
        self.assertEqual(self.world.election.tally("R1")["total_cast"], 1)
        self.assertEqual(self.world.election.tally("R2")["total_cast"], 1)

    def test_closed_round_rejects_more_votes(self):
        self.world.election.close_round("R1", closed_at=T_VOTE1)
        with self.assertRaises(RoundClosed):
            self.cast_r1()

    def test_unaccompanied_read_cannot_fund_vote(self):
        bare = self.world.terminals[self.b1].resolver.resolve(
            "mot-4d2a91c7e5", "en", n=2, now=T_READ1)
        record = self.world.desk.record_reading(
            meeting_id=MEETING_ID, section="§广播", revision=self.rev1,
            result=bare, requested_locale="en", created_at=T_READ1,
            accompanied=False)
        from festival_catalog.agenda import AgendaError
        with self.assertRaises(AgendaError):
            self.world.desk.confirm(record, ballot_no=self.b1,
                                    round_id="R1", at=T_READ1)


class DelegationVotingTests(unittest.TestCase):
    def _world_with_delegation(self, tmpdir: str, valid_until: datetime):
        world = CouncilWorld(tmpdir)
        world.set_handover_key(seal.new_key())
        g, d = "BN-0101", "BN-0102"
        world.add_terminal(ballot_no=g, seat_no="D-01", member_id="member-wang",
                           locale="en", font_tags={"latin"}, supported_schema=1,
                           legacy_catalog=legacy_arabic(), font_name="en-g")
        world.add_terminal(ballot_no=d, seat_no="D-02", member_id="member-li",
                           locale="en", font_tags={"latin"}, supported_schema=1,
                           legacy_catalog=legacy_arabic(), font_name="en-d")
        world.open_meeting(T_OPEN)
        ticket_g = world.check_in(g, T_CK, ticket_id="TKT-G")
        ticket_d = world.check_in(d, T_CK, ticket_id="TKT-D")
        rev = revision_sem1_tr1()
        world.distribute(g, rev, now=T_OPEN)
        world.activate(g, now=T_READ1)
        world.election.open_round(
            VoteScope(MEETING_ID, "R-DEL", MOTION_ID, "sem-1"), opened_at=T_R1OPEN)
        outcome_g = world.read_and_confirm(
            g, rev, section="§委托方读案", at=T_READ1, round_id="R-DEL",
            n=2, receipt_id="RCP-G")
        world.register.add_delegation(
            g, d, valid_from=T_OPEN, valid_until=valid_until,
            delegation_id="DLG-1")
        return world, g, d, ticket_g, ticket_d, outcome_g

    def test_delegation_in_window_counts_under_grantor(self):
        with tempfile.TemporaryDirectory() as tmp:
            world, g, d, _tg, ticket_d, outcome_g = self._world_with_delegation(
                tmp, datetime.fromisoformat("2026-11-28T11:00:00+04:00"))
            vote = world.cast(d, ticket_d, CHOICE_FOR, outcome_g.receipt,
                              T_VOTE1, round_id="R-DEL", on_behalf=g,
                              vote_id="V-DEL")
            self.assertEqual(vote.counted_ballot, g)
            self.assertEqual(vote.cast_by, d)
            tally = world.election.tally("R-DEL")
            self.assertEqual(tally["ballots"], {g: CHOICE_FOR})
            self.assertNotIn(d, tally["ballots"])

    def test_delegation_expired_rejected_and_not_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            # 有效期上界恰为投票时刻：开区间已失效（只改委托有效期）
            world, g, d, _tg, ticket_d, outcome_g = self._world_with_delegation(
                tmp, T_VOTE1)
            with self.assertRaises(InvalidBallot):
                world.cast(d, ticket_d, CHOICE_FOR, outcome_g.receipt,
                           T_VOTE1, round_id="R-DEL", on_behalf=g)
            self.assertEqual(world.election.tally("R-DEL")["total_cast"], 0)

    def test_delegation_to_wrong_delegate_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            world, g, d, _tg, ticket_d, outcome_g = self._world_with_delegation(
                tmp, datetime.fromisoformat("2026-11-28T11:00:00+04:00"))
            other = "BN-0103"
            world.register.add_seat("D-03", "member-zhao", ballot_no=other)
            ticket_other = world.register.check_in(other, MEETING_ID, T_CK,
                                                   ticket_id="TKT-O")
            with self.assertRaises(InvalidBallot):
                world.cast(other, ticket_other, CHOICE_FOR, outcome_g.receipt,
                           T_VOTE1, round_id="R-DEL", on_behalf=g)


class TwoRegionOldDeviceTests(unittest.TestCase):
    """两台不同地区旧机经修复后的交接真正读出同一份动议并投票影响统计。"""

    def test_ar_and_ru_old_devices_votes_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            world = CouncilWorld(tmp)
            world.set_handover_key(seal.new_key())
            world.add_terminal(ballot_no="BN-AR", seat_no="B-02",
                               member_id="m-haddad", locale="ar-AE",
                               font_tags={"arabic"}, supported_schema=1,
                               legacy_catalog=legacy_arabic(),
                               font_name="ar-legacy")
            world.add_terminal(ballot_no="BN-RU", seat_no="C-03",
                               member_id="m-volkov", locale="ru-RU",
                               font_tags={"cyrillic"}, supported_schema=1,
                               legacy_catalog=legacy_russian(),
                               font_name="ru-legacy")
            world.open_meeting(T_OPEN)
            t_ar = world.check_in("BN-AR", T_CK, ticket_id="TKT-AR")
            t_ru = world.check_in("BN-RU", T_CK, ticket_id="TKT-RU")
            rev = revision_sem1_tr1()
            # 关键：now == unveil 的开场当点交接在修复后必须成功
            world.distribute("BN-AR", rev, now=T_OPEN)
            world.distribute("BN-RU", rev, now=T_OPEN)
            world.activate("BN-AR", now=T_READ1)
            world.activate("BN-RU", now=T_READ1)
            world.election.open_round(
                VoteScope(MEETING_ID, "R-OLD", MOTION_ID, "sem-1"),
                opened_at=T_R1OPEN)
            o_ar = world.read_and_confirm("BN-AR", rev, section="§阿机读案",
                                           at=T_READ1, round_id="R-OLD", n=2,
                                           receipt_id="RCP-AR")
            o_ru = world.read_and_confirm("BN-RU", rev, section="§俄机读案",
                                           at=T_READ1, round_id="R-OLD", n=2,
                                           receipt_id="RCP-RU")
            self.assertIn("معرضين تراثيين", o_ar.result.text)
            self.assertEqual(o_ar.record.display["plural_category"], "two")
            self.assertIn("2 наследные выставки", o_ru.result.text)
            self.assertEqual(o_ru.record.display["plural_category"], "few")
            world.cast("BN-AR", t_ar, CHOICE_FOR, o_ar.receipt, T_VOTE1,
                       round_id="R-OLD", vote_id="V-AR")
            world.cast("BN-RU", t_ru, CHOICE_AGAINST, o_ru.receipt, T_VOTE1,
                       round_id="R-OLD", vote_id="V-RU")
            tally = world.election.tally("R-OLD")
            self.assertEqual(tally["counts"],
                             {CHOICE_FOR: 1, CHOICE_AGAINST: 1, "abstain": 0})
            self.assertTrue(tally["chain_ok"])
            ok, errors = world.verify_all()
            self.assertTrue(ok, errors)


if __name__ == "__main__":
    unittest.main(verbosity=2)
