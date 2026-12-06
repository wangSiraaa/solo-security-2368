# -*- coding: utf-8 -*-
"""席位簿：席次、馆友私密身份、匿名票号、委托期与出票入口。

隐私边界（题面硬要求）：
  * 席位簿内部保存 ``member_id``（席位持有人）与匿名票号的对应关系，
    但对外只提供 ``public_status`` / 按匿名编号查有效性的视图，
    返回内容**不含**持有人身份；计票结果也只按匿名票号聚合。
  * 票号不是预存即有效：必须先经 ``open_meeting``（开会入口），
    再经 ``check_in``（签到入口）才由席位簿签名“出票”（BallotTicket）。
  * 委托（proxy）只在 ``[valid_from, valid_until)`` 窗口内有效；
    受托方持自己签到取得的票，以 ``on_behalf=委托人票号`` 投票，
    票仍计入委托席的匿名票号，窗口外一律拒绝。
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime

from .signing import DeskSigner, new_opaque_id


class SeatError(Exception):
    pass


class MeetingNotOpen(SeatError):
    pass


class TicketError(SeatError):
    pass


class DelegationError(SeatError):
    pass


def _iso(value: datetime | str) -> str:
    return value.isoformat() if isinstance(value, datetime) else str(value)


def _dt(value: datetime | str) -> datetime:
    return value if isinstance(value, datetime) else datetime.fromisoformat(value)


@dataclass
class BallotTicket:
    """开会 + 签到后真正签发的匿名票券（投票时出示并验签）。"""

    ticket_id: str
    ballot_no: str
    seat_no: str
    meeting_id: str
    issued_at: str
    signature: str = ""

    def signing_body(self) -> dict:
        return {
            "ticket_id": self.ticket_id,
            "ballot_no": self.ballot_no,
            "seat_no": self.seat_no,
            "meeting_id": self.meeting_id,
            "issued_at": self.issued_at,
        }

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "BallotTicket":
        return cls(**data)


@dataclass
class Delegation:
    delegation_id: str
    grantor: str                 # 委托席的匿名票号（票计入此号）
    delegate: str                # 受托馆友的匿名票号（实际出票/操作方）
    valid_from: datetime
    valid_until: datetime

    def active_at(self, now: datetime) -> bool:
        return self.valid_from <= now < self.valid_until

    def to_dict(self) -> dict:
        return {
            "delegation_id": self.delegation_id,
            "grantor": self.grantor,
            "delegate": self.delegate,
            "valid_from": _iso(self.valid_from),
            "valid_until": _iso(self.valid_until),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Delegation":
        return cls(
            delegation_id=data["delegation_id"],
            grantor=data["grantor"],
            delegate=data["delegate"],
            valid_from=_dt(data["valid_from"]),
            valid_until=_dt(data["valid_until"]),
        )


@dataclass
class Seat:
    seat_no: str                 # 席次（如 A-01），不是持有人姓名
    member_id: str               # 席位持有人的私密标识（仅簿内可见）
    ballot_no: str               # 该席的匿名票号
    checked_in_at: str | None = None


class SeatRegister:
    def __init__(self, signer: DeskSigner | None = None,
                 path: str | os.PathLike | None = None):
        self.signer = signer or DeskSigner()
        self.path = os.fspath(path) if path else None
        self.seats: dict[str, Seat] = {}          # ballot_no -> Seat
        self._seats_by_no: dict[str, Seat] = {}   # seat_no -> Seat
        self.meetings: dict[str, datetime] = {}   # meeting_id -> 开会时刻
        self.tickets: dict[tuple[str, str], BallotTicket] = {}
        self.checkin_events: list[dict] = []
        self.delegations: list[Delegation] = []
        if self.path and os.path.exists(self.path):
            self._load()

    # ------------------------------------------------------------ 席位管理
    def add_seat(self, seat_no: str, member_id: str,
                 ballot_no: str | None = None) -> str:
        if seat_no in self._seats_by_no:
            raise SeatError(f"席次 {seat_no} 已登记")
        ballot_no = ballot_no or new_opaque_id("BN")
        if ballot_no in self.seats:
            raise SeatError(f"匿名票号 {ballot_no} 已被占用")
        seat = Seat(seat_no=seat_no, member_id=member_id, ballot_no=ballot_no)
        self.seats[ballot_no] = seat
        self._seats_by_no[seat_no] = seat
        self._save()
        return ballot_no

    def member_of(self, ballot_no: str) -> str:
        """仅供席位簿内部/经授权的存证流程使用；公开查询不得调用。"""
        seat = self.seats.get(ballot_no)
        if seat is None:
            raise SeatError(f"匿名票号 {ballot_no} 不在席位簿")
        return seat.member_id

    # ------------------------------------------------------------ 开会入口
    def open_meeting(self, meeting_id: str, at: datetime | str) -> datetime:
        opened = _dt(at)
        if meeting_id in self.meetings:
            raise SeatError(f"会议 {meeting_id} 已开过，不能重复开")
        self.meetings[meeting_id] = opened
        self._save()
        return opened

    def is_meeting_open(self, meeting_id: str, at: datetime | str | None = None
                        ) -> bool:
        opened = self.meetings.get(meeting_id)
        if opened is None:
            return False
        if at is None:
            return True
        return _dt(at) >= opened

    # ------------------------------------------------------------ 签到入口（出票）
    def check_in(self, ballot_no: str, meeting_id: str,
                 at: datetime | str, *,
                 ticket_id: str | None = None) -> BallotTicket:
        seat = self.seats.get(ballot_no)
        if seat is None:
            raise TicketError(f"匿名票号 {ballot_no} 不在席位簿，无法签到")
        opened = self.meetings.get(meeting_id)
        if opened is None:
            raise MeetingNotOpen(f"会议 {meeting_id} 尚未经开会入口开启")
        moment = _dt(at)
        if moment < opened:
            raise TicketError("签到时刻早于开会时刻，出票无效")
        existing = self.tickets.get((meeting_id, ballot_no))
        if existing is not None:
            # 同一会同一票号重复签到：返回已签发的票，不重复出票
            self.checkin_events.append(
                {"ballot_no": ballot_no, "meeting_id": meeting_id,
                 "at": _iso(moment), "event": "checkin-repeat"})
            self._save()
            return existing
        ticket = BallotTicket(
            ticket_id=ticket_id or new_opaque_id("TKT"),
            ballot_no=ballot_no,
            seat_no=seat.seat_no,
            meeting_id=meeting_id,
            issued_at=_iso(moment),
        )
        ticket.signature = self.signer.sign_object(ticket.signing_body())
        self.tickets[(meeting_id, ballot_no)] = ticket
        seat.checked_in_at = ticket.issued_at
        self.checkin_events.append(
            {"ballot_no": ballot_no, "meeting_id": meeting_id,
             "at": ticket.issued_at, "event": "checkin-issued",
             "ticket_id": ticket.ticket_id})
        self._save()
        return ticket

    def verify_ticket(self, ticket: BallotTicket) -> bool:
        if not self.signer.verify_object(ticket.signing_body(), ticket.signature):
            return False
        issued = self.tickets.get((ticket.meeting_id, ticket.ballot_no))
        return issued is not None and issued.ticket_id == ticket.ticket_id

    def ticket_for(self, ballot_no: str, meeting_id: str
                   ) -> BallotTicket | None:
        return self.tickets.get((meeting_id, ballot_no))

    # ------------------------------------------------------------ 委托期
    def add_delegation(self, grantor: str, delegate: str, *,
                       valid_from: datetime | str,
                       valid_until: datetime | str,
                       delegation_id: str | None = None) -> Delegation:
        if grantor not in self.seats:
            raise DelegationError(f"委托方票号 {grantor} 不在席位簿")
        if delegate not in self.seats:
            raise DelegationError(f"受托方票号 {delegate} 不在席位簿")
        if grantor == delegate:
            raise DelegationError("不能对自己设立委托")
        start, end = _dt(valid_from), _dt(valid_until)
        if end <= start:
            raise DelegationError("委托有效期必须是合法区间（valid_until > valid_from）")
        delegation = Delegation(
            delegation_id=delegation_id or new_opaque_id("DLG"),
            grantor=grantor, delegate=delegate,
            valid_from=start, valid_until=end)
        self.delegations.append(delegation)
        self._save()
        return delegation

    def active_delegation_for(self, grantor: str,
                              now: datetime | str) -> Delegation | None:
        moment = _dt(now)
        active = [d for d in self.delegations
                  if d.grantor == grantor and d.active_at(moment)]
        if not active:
            return None
        # 同一委托席在同一时刻若有多份，取最晚设立的一份
        return active[-1]

    # ------------------------------------------------------------ 匿名有效性查询
    def public_status(self, ballot_no: str, *,
                      at: datetime | str | None = None,
                      meeting_id: str | None = None) -> dict:
        """按匿名票号查有效性；输出绝不包含席位持有人身份。"""
        seat = self.seats.get(ballot_no)
        if seat is None:
            return {"ballot_no": ballot_no, "known": False, "valid": False,
                    "reason": "席位簿中无此匿名票号"}
        moment = _dt(at) if at is not None else None
        ticket = None
        if meeting_id is not None:
            ticket = self.tickets.get((meeting_id, ballot_no))
        delegations = [
            {"delegation_id": d.delegation_id, "delegate": d.delegate,
             "valid_from": d.valid_from.isoformat(),
             "valid_until": d.valid_until.isoformat(),
             "active": d.active_at(moment) if moment else None}
            for d in self.delegations if d.grantor == ballot_no]
        return {
            "ballot_no": ballot_no,
            "known": True,
            # 席次是位置编号，不是持有人身份；member_id 刻意不输出
            "seat_no": seat.seat_no,
            "checked_in_at": seat.checked_in_at,
            "ticket_issued": ticket is not None if meeting_id else
                             any(b == ballot_no for (_, b) in self.tickets),
            "meeting_id": meeting_id or
                          next((m for (m, b) in self.tickets if b == ballot_no), None),
            "delegations": delegations,
            "valid": True,
        }

    # ------------------------------------------------------------ 持久化（席位簿私存）
    def to_dict(self) -> dict:
        return {
            "signer_key": self.signer.key,
            "seats": [asdict(s) for s in self.seats.values()],
            "meetings": {m: t.isoformat() for m, t in self.meetings.items()},
            "tickets": [t.to_dict() for t in self.tickets.values()],
            "checkin_events": self.checkin_events,
            "delegations": [d.to_dict() for d in self.delegations],
        }

    def _save(self) -> None:
        if not self.path:
            return
        directory = os.path.dirname(self.path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(self.to_dict(), handle, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def _load(self) -> None:
        with open(self.path, encoding="utf-8") as handle:
            data = json.load(handle)
        if data.get("signer_key"):
            self.signer = DeskSigner(data["signer_key"])
        for raw in data.get("seats", []):
            seat = Seat(**raw)
            self.seats[seat.ballot_no] = seat
            self._seats_by_no[seat.seat_no] = seat
        self.meetings = {m: _dt(t) for m, t in data.get("meetings", {}).items()}
        for raw in data.get("tickets", []):
            ticket = BallotTicket.from_dict(raw)
            self.tickets[(ticket.meeting_id, ticket.ballot_no)] = ticket
        self.checkin_events = data.get("checkin_events", [])
        self.delegations = [Delegation.from_dict(d)
                            for d in data.get("delegations", [])]
