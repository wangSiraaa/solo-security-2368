# -*- coding: utf-8 -*-
"""会场装配门面：把目录交接/解析、议程台签录、席位簿出票与计票串成一条链。

排演脚本 ``meeting_rehearsal.py`` 与测试都通过 ``CouncilWorld`` 操作，
保证“读案记录 → 确认回执 → 范围相符的投票 → 计入结果”是同一条可核查链路。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime

from .agenda import AgendaDesk, ConfirmationReceipt, ReadingRecord, SupplementNote
from .client import Resolver, Store
from .devices import Font
from .election import Election
from .meeting_data import (MEETING_ID, MOTION_CATALOG_ID, MOTION_EMBARGO,
                           MOTION_KEY_ID, MOTION_OPAQUE, build_motion_token)
from .catalog import build_public_package
from .proposal import (ChangeClassification, ProposalRevision,
                       classify_revisions)
from .seatbook import BallotTicket, SeatRegister
from .signing import DeskSigner


@dataclass
class Terminal:
    ballot_no: str
    seat_no: str
    locale: str
    font: Font
    supported_schema: int
    store: Store
    resolver: Resolver


@dataclass
class ReadOutcome:
    terminal: Terminal
    result: object
    record: ReadingRecord
    receipt: ConfirmationReceipt | None
    supplement: SupplementNote | None


def build_motion_package() -> dict:
    return build_public_package([MOTION_EMBARGO], catalog_id=MOTION_CATALOG_ID)


def supplement_note_for(revision: ProposalRevision, text: str,
                        at: datetime,
                        classification: ChangeClassification | None = None
                        ) -> SupplementNote | None:
    if not revision.supplement_id:
        return None
    changes = []
    kind = "substantive"
    detail = revision.change_note
    if classification is not None:
        kind = classification.kind
        changes = classification.to_dict()["changed_qualifiers"]
        detail = classification.reason
    return SupplementNote(
        supplement_id=revision.supplement_id,
        revision_from=revision.parent_semantic_rev or "sem-1",
        revision_to=revision.semantic_rev,
        kind=kind,
        changed_qualifiers=changes,
        observed_text=text,
        observed_at=at.isoformat(),
        detail=detail,
    )


class CouncilWorld:
    """一个教学会场的完整状态（工作目录内落盘席位簿与议程账本）。"""

    def __init__(self, workdir: str, *, desk_key: str | None = None,
                 register_key: str | None = None):
        self.workdir = workdir
        os.makedirs(workdir, exist_ok=True)
        self.desk = AgendaDesk(
            desk_key,
            ledger_path=os.path.join(workdir, "agenda_readings.jsonl"),
            receipts_path=os.path.join(workdir, "confirmation_receipts.jsonl"))
        self.register = SeatRegister(
            DeskSigner(register_key) if register_key else None,
            path=os.path.join(workdir, "seatbook.json"))
        self.election = Election(self.register, self.desk)
        self.package = build_motion_package()
        self.key: str | None = None
        self.terminals: dict[str, Terminal] = {}

    def set_handover_key(self, key: str) -> None:
        """会场编制方把密封分支密钥交给获准终端（合法交接的前提）。"""
        self.key = key

    def add_terminal(self, *, ballot_no: str, seat_no: str, member_id: str,
                     locale: str, font_tags: set[str], supported_schema: int,
                     legacy_catalog: dict, font_name: str | None = None
                     ) -> Terminal:
        if self.key is None:
            raise RuntimeError("尚未 set_handover_key")
        self.register.add_seat(seat_no, member_id, ballot_no=ballot_no)
        root = os.path.join(self.workdir, "terminals", ballot_no)
        store = Store(root)
        store.install_public(self.package)
        store.attach_legacy(legacy_catalog)
        store.handover_key(MOTION_KEY_ID, self.key)
        font = Font(font_name or f"font-{ballot_no}", font_tags)
        resolver = Resolver(store, font)
        terminal = Terminal(ballot_no, seat_no, locale, font,
                            supported_schema, store, resolver)
        self.terminals[ballot_no] = terminal
        return terminal

    def open_meeting(self, at: datetime | str,
                     meeting_id: str = MEETING_ID) -> datetime:
        return self.register.open_meeting(meeting_id, at)

    def check_in(self, ballot_no: str, at: datetime | str,
                 meeting_id: str = MEETING_ID,
                 ticket_id: str | None = None) -> BallotTicket:
        return self.register.check_in(ballot_no, meeting_id, at,
                                      ticket_id=ticket_id)

    def distribute(self, ballot_no: str, revision: ProposalRevision, *,
                   now: datetime | str | None = None,
                   schema_override: int | None = None,
                   replace: bool = False) -> bytes:
        """把某语义版次的密封分支交接就位到指定终端。"""
        terminal = self.terminals[ballot_no]
        rev = revision
        if schema_override is not None and schema_override != revision.branch_schema:
            import dataclasses
            rev = dataclasses.replace(revision, branch_schema=schema_override)
        token = build_motion_token(rev, self.key)  # type: ignore[arg-type]
        moment = now or datetime.fromisoformat(revision.unveil_at)
        if replace:
            terminal.store.replace_branch(
                MOTION_OPAQUE, token,
                supported_schema=terminal.supported_schema, now=moment)
        else:
            terminal.store.install_branch(
                token, supported_schema=terminal.supported_schema, now=moment)
        return token

    def activate(self, ballot_no: str, *, now: datetime) -> list[str]:
        return self.terminals[ballot_no].store.activate_at_unveil(now=now)

    def read_and_confirm(self, ballot_no: str, revision: ProposalRevision, *,
                         section: str, at: datetime, round_id: str,
                         n: int = 2, gender: str | None = None,
                         honorific: str | None = None,
                         accompanied: bool = True,
                         attendant_id: str | None = "CLK-01",
                         classification: ChangeClassification | None = None,
                         with_supplement: bool | None = None,
                         receipt_id: str | None = None) -> ReadOutcome:
        """终端实际解析动议 → 议程台签读案记录 → （陪同）换发回执。"""
        terminal = self.terminals[ballot_no]
        result = terminal.resolver.resolve(
            MOTION_OPAQUE, terminal.locale, n=n,
            gender=gender, honorific=honorific, now=at)
        supplements = None
        if with_supplement is True or \
                (with_supplement is None and revision.supplement_id):
            supplements = [supplement_note_for(
                revision, result.text, at, classification)]
        record = self.desk.record_reading(
            meeting_id=MEETING_ID, section=section, revision=revision,
            result=result, requested_locale=terminal.locale, created_at=at,
            reader_ballot=ballot_no, accompanied=accompanied,
            attendant_id=attendant_id, supplements=supplements,
            gender=gender, honorific=honorific)
        receipt = None
        if accompanied:
            receipt = self.desk.confirm(
                record, ballot_no=ballot_no, round_id=round_id,
                at=at, receipt_id=receipt_id)
        supplement = supplements[0] if supplements else None
        return ReadOutcome(terminal, result, record, receipt, supplement)

    def cast(self, ballot_no: str, ticket: BallotTicket, choice: str,
             receipt: ConfirmationReceipt, at: datetime, *,
             round_id: str, on_behalf: str | None = None,
             vote_id: str | None = None):
        return self.election.cast(
            ticket, choice, receipt=receipt, at=at,
            round_id=round_id, on_behalf=on_behalf, vote_id=vote_id)

    def query_ballot(self, ballot_no: str, *, at: datetime | None = None
                      ) -> dict:
        """按匿名票号查有效性：席位簿隐私视图 + 各轮状态，无持有人身份。"""
        status = self.register.public_status(
            ballot_no, at=at, meeting_id=MEETING_ID)
        status["rounds"] = self.election.ballot_status(ballot_no)["rounds"]
        return status

    def verify_all(self) -> tuple[bool, list[str]]:
        return self.desk.verify_books()
