# -*- coding: utf-8 -*-
"""轮次表决：只接受与实际读案范围相符的票，一票一号一轮一次。

计票约束（对应题面）：
  * 票必须来自 ``SeatRegister.check_in`` 经开会+签到签发的有效 BallotTicket；
  * 票必须附上议程台签发、且经复验的 ``ConfirmationReceipt``，
    回执的 (会议, 轮次, 实体提案, 语义版次) 必须与当前轮次完全一致
    ——读的是 sem-1 就不能投 sem-2 的轮次，反之亦然；
  * 委托投票须有覆盖投票时刻的有效委托，且回执属于被代投的委托席票号；
  * 每个匿名票号在每轮至多计入一次，回执也不可跨票复用；
    重复投票抛 DuplicateVote，绝不重复计入；
  * 每张选票入哈希链并签名，``tally`` 给出按匿名编号的结果与链校验。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime

from .agenda import AgendaDesk, ConfirmationReceipt
from .seatbook import BallotTicket, SeatRegister
from .signing import DeskSigner, canonical_json, new_opaque_id, sha256_hex

CHOICE_FOR = "for"
CHOICE_AGAINST = "against"
CHOICE_ABSTAIN = "abstain"
CHOICES = (CHOICE_FOR, CHOICE_AGAINST, CHOICE_ABSTAIN)


class VoteError(Exception):
    pass


class RoundClosed(VoteError):
    pass


class ScopeMismatch(VoteError):
    pass


class DuplicateVote(VoteError):
    pass


class InvalidBallot(VoteError):
    pass


@dataclass(frozen=True)
class VoteScope:
    meeting_id: str
    round_id: str
    motion_id: str
    semantic_rev: str

    def matches_receipt(self, receipt: ConfirmationReceipt) -> bool:
        return receipt.scope_matches(
            meeting_id=self.meeting_id, round_id=self.round_id,
            motion_id=self.motion_id, semantic_rev=self.semantic_rev)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class VoteRecord:
    vote_id: str
    scope: VoteScope
    counted_ballot: str        # 计入结果的席位匿名票号（委托时为委托方）
    cast_by: str               # 实际出示票券的票号（委托时为受托方）
    choice: str
    receipt_id: str
    cast_at: str
    prev_hash: str
    vote_hash: str = ""
    signature: str = ""

    def signed_body(self) -> dict:
        return {
            "vote_id": self.vote_id,
            "scope": self.scope.to_dict(),
            "counted_ballot": self.counted_ballot,
            "cast_by": self.cast_by,
            "choice": self.choice,
            "receipt_id": self.receipt_id,
            "cast_at": self.cast_at,
            "prev_hash": self.prev_hash,
        }

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Round:
    scope: VoteScope
    opened_at: str
    votes: dict[str, VoteRecord] = field(default_factory=dict)  # counted_ballot -> vote
    used_receipts: set[str] = field(default_factory=set)
    tail_hash: str = "0" * 64
    closed: bool = False
    sealed_summary: dict | None = None


class Election:
    def __init__(self, register: SeatRegister, desk: AgendaDesk,
                 signer: DeskSigner | None = None):
        self.register = register
        self.desk = desk
        self.signer = signer or DeskSigner()
        self.rounds: dict[str, Round] = {}

    # ------------------------------------------------------------ 轮次
    def open_round(self, scope: VoteScope, *, opened_at: datetime | str) -> Round:
        if scope.round_id in self.rounds:
            raise VoteError(f"轮次 {scope.round_id} 已存在")
        opened_iso = opened_at.isoformat() if isinstance(opened_at, datetime) \
            else str(opened_at)
        round_ = Round(scope=scope, opened_at=opened_iso)
        self.rounds[scope.round_id] = round_
        return round_

    def close_round(self, round_id: str, *, closed_at: datetime | str) -> dict:
        round_ = self._require_round(round_id)
        if round_.closed:
            raise RoundClosed(f"轮次 {round_id} 已封存")
        summary = self.tally(round_id)
        closed_iso = closed_at.isoformat() if isinstance(closed_at, datetime) \
            else str(closed_at)
        summary["round_id"] = round_id
        summary["closed_at"] = closed_iso
        summary["seal_signature"] = self.signer.sign_object(summary)
        round_.closed = True
        round_.sealed_summary = summary
        return summary

    # ------------------------------------------------------------ 投票
    def cast(self, ticket: BallotTicket, choice: str, *,
             receipt: ConfirmationReceipt,
             at: datetime | str,
             round_id: str | None = None,
             on_behalf: str | None = None,
             vote_id: str | None = None) -> VoteRecord:
        rid = round_id or ticket.meeting_id  # 显式轮次优先
        round_ = self._require_round(rid)
        if round_.closed:
            raise RoundClosed(f"轮次 {rid} 已封存，不再接受投票")
        if choice not in CHOICES:
            raise VoteError(f"非法表决选项：{choice!r}（可选 {CHOICES}）")

        # 1) 票券必须是本席位簿经开会+签到签发的有效票
        if not self.register.verify_ticket(ticket):
            raise InvalidBallot("票券签名或出票记录核验失败")
        if ticket.meeting_id != round_.scope.meeting_id:
            raise ScopeMismatch("票券所属会议与轮次会议不一致")

        # 2) 回执必须真实、签名有效，且与本轮读案范围完全相符
        stored = self.desk.receipts.get(receipt.receipt_id)
        if stored is None or stored is not receipt:
            raise InvalidBallot("确认回执不在议程台回执簿中")
        if not self.desk.receipts.verify(receipt):
            raise InvalidBallot("确认回执签名核验失败")
        if not round_.scope.matches_receipt(receipt):
            raise ScopeMismatch(
                f"读案范围 {receipt.motion_id}/{receipt.semantic_rev}"
                f"/{receipt.round_id} 与本轮 {round_.scope.motion_id}/"
                f"{round_.scope.semantic_rev}/{round_.scope.round_id} 不符")

        # 3) 确定计入票号；委托必须在有效期内且受托方与票券一致
        counted = on_behalf or ticket.ballot_no
        if counted not in self.register.seats:
            raise InvalidBallot(f"计入票号 {counted} 不在席位簿")
        if on_behalf is not None:
            if on_behalf == ticket.ballot_no:
                raise VoteError("on_behalf 与持票票号相同，无需委托")
            delegation = self.register.active_delegation_for(on_behalf, at)
            if delegation is None or delegation.delegate != ticket.ballot_no:
                raise InvalidBallot(
                    f"票号 {ticket.ballot_no} 在投票时刻对 {on_behalf} "
                    "没有有效委托（委托期不符或受托方不一致）")
        if receipt.ballot_no != counted:
            raise ScopeMismatch(
                f"回执属于读案票号 {receipt.ballot_no}，"
                f"不能为计入票号 {counted} 的表决背书")

        # 4) 去重：同一票号每轮一次；同一回执不可复用
        if counted in round_.votes:
            raise DuplicateVote(
                f"匿名票号 {counted} 在轮次 {rid} 已投过票，不得重复计入")
        if receipt.receipt_id in round_.used_receipts:
            raise DuplicateVote(
                f"回执 {receipt.receipt_id} 已用于轮次 {rid} 的投票")

        cast_iso = at.isoformat() if isinstance(at, datetime) else str(at)
        vote = VoteRecord(
            vote_id=vote_id or new_opaque_id("VOTE"),
            scope=round_.scope,
            counted_ballot=counted,
            cast_by=ticket.ballot_no,
            choice=choice,
            receipt_id=receipt.receipt_id,
            cast_at=cast_iso,
            prev_hash=round_.tail_hash,
        )
        vote.vote_hash = sha256_hex(canonical_json(vote.signed_body()))
        vote.signature = self.signer.sign(vote.vote_hash)

        # 5) 入链计票（字典去重已在上面保证）
        round_.votes[counted] = vote
        round_.used_receipts.add(receipt.receipt_id)
        round_.tail_hash = vote.vote_hash
        return vote

    # ------------------------------------------------------------ 计票与核查
    def tally(self, round_id: str) -> dict:
        round_ = self._require_round(round_id)
        counts = {CHOICE_FOR: 0, CHOICE_AGAINST: 0, CHOICE_ABSTAIN: 0}
        ballots: dict[str, str] = {}
        for counted, vote in round_.votes.items():
            counts[vote.choice] += 1
            ballots[counted] = vote.choice
        chain_ok, chain_errors = self.verify_chain(round_id)
        return {
            "round_id": round_id,
            "scope": round_.scope.to_dict(),
            "counts": counts,
            "total_cast": len(round_.votes),
            "ballots": ballots,           # 仅匿名票号 -> 选择，无持有人信息
            "chain_ok": chain_ok,
            "chain_errors": chain_errors,
            "tail_hash": round_.tail_hash,
            "sealed": round_.closed,
        }

    def verify_chain(self, round_id: str) -> tuple[bool, list[str]]:
        round_ = self._require_round(round_id)
        errors: list[str] = []
        prev = "0" * 64
        for vote in round_.votes.values():  # 插入顺序即入链顺序
            expected = sha256_hex(canonical_json(vote.signed_body()))
            if vote.prev_hash != prev:
                errors.append(f"{vote.vote_id}: 选票链断裂")
            if not _eq(expected, vote.vote_hash):
                errors.append(f"{vote.vote_id}: 选票哈希不符")
            if not self.signer.verify(vote.vote_hash, vote.signature):
                errors.append(f"{vote.vote_id}: 选票签名核验失败")
            prev = vote.vote_hash
        if prev != round_.tail_hash and round_.votes:
            errors.append("轮次链尾与最后一张选票不一致")
        return (not errors), errors

    def ballot_status(self, ballot_no: str) -> dict:
        """按匿名票号汇总各轮有效性（不含持有人身份）。"""
        rounds = []
        for rid, round_ in self.rounds.items():
            vote = round_.votes.get(ballot_no)
            rounds.append({
                "round_id": rid,
                "motion_id": round_.scope.motion_id,
                "semantic_rev": round_.scope.semantic_rev,
                "voted": vote is not None,
                "choice": vote.choice if vote else None,
                "cast_by": vote.cast_by if vote else None,
                "sealed": round_.closed,
            })
        return {"ballot_no": ballot_no, "rounds": rounds}

    def _require_round(self, round_id: str) -> Round:
        round_ = self.rounds.get(round_id)
        if round_ is None:
            raise VoteError(f"未知表决轮次 {round_id}")
        return round_


def _eq(a: str, b: str) -> bool:
    import hmac
    return hmac.compare_digest(a, b)
