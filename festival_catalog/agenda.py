# -*- coding: utf-8 -*-
"""议程台：可核查的每节读案记录与陪同阅读确认回执。

规则（对应题面）：
  1. 议程台为每个议程节、每台实际读取的终端签出 ``ReadingRecord``，
     内含：实体提案 ID、语义版次/译文版次、语义指纹、语言展示依据
     （locale 回退链、复数类别、命中变体、来源链 trace、字体）、
     当场出现的补译（SupplementNote）、陪读书记员与时间。
  2. 记录用议程台密钥 HMAC 签名并串成哈希链，任何改写都会被
     ``verify_chain`` 发现；记录可落盘为 JSONL 留存。
  3. **只有显式陪同阅读（accompanied=True 且有书记员）的场次**才能
     换发 ``ConfirmationReceipt``；普通解析/广播宣读产生的记录
     （accompanied=False）永远不能被自动记作确认。
  4. 回执绑定匿名票号 + 会议 + 轮次 + 实体提案 + 语义版次，
     席位簿/计票处据此只接受与实际读案范围相符的表决。
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime

from .client import ResolveResult
from .plurals import category, locale_chain
from .proposal import ProposalRevision
from .signing import DeskSigner, canonical_json, new_opaque_id, sha256_hex

GENESIS_HASH = "0" * 64


class AgendaError(Exception):
    pass


@dataclass
class DisplayBasis:
    """“语言展示依据”：为什么屏幕上是这句译文。"""

    requested_locale: str
    chain: list[str]
    n: int | None
    plural_category: str | None
    gender: str | None
    honorific: str | None
    provenance: str
    resolved_key: str
    font_name: str | None
    rtl: bool
    text: str
    text_sha256: str
    selected_variant: dict | None
    trace: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


def capture_display_basis(result: ResolveResult, *, requested_locale: str,
                         gender: str | None = None,
                         honorific: str | None = None) -> DisplayBasis:
    """从解析结果抽取可核查的展示依据。"""
    n = result.n
    cat = category(requested_locale, n or 1) if n is not None else None
    return DisplayBasis(
        requested_locale=requested_locale,
        chain=locale_chain(requested_locale),
        n=n,
        plural_category=cat,
        gender=gender,
        honorific=honorific,
        provenance=result.provenance,
        resolved_key=result.key,
        font_name=result.font_name,
        rtl=result.rtl,
        text=result.text,
        text_sha256=sha256_hex(result.text.encode("utf-8")),
        selected_variant=result.chosen_variant,
        trace=list(result.trace),
    )


@dataclass
class SupplementNote:
    """当场出现的补译（如投票中段送达的限定语修订译文）。"""

    supplement_id: str
    revision_from: str
    revision_to: str
    kind: str                       # display_only / substantive
    changed_qualifiers: list[dict]
    observed_text: str
    observed_at: str
    detail: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ReadingRecord:
    record_id: str
    meeting_id: str
    section: str                    # 议程节，如 “§2 动议首读”
    motion_id: str                  # 实体提案
    semantic_rev: str               # 语义版次
    translation_rev: str | None     # 译文展示版次
    content_hash: str               # 语义框架指纹
    reader_ballot: str | None       # 实际读取终端对应的匿名票号
    accompanied: bool               # 是否有议程台陪同阅读
    attendant_id: str | None        # 陪读书记员（accompanied=True 时必填）
    created_at: str
    display: dict
    supplements: list[dict] = field(default_factory=list)
    prev_hash: str = GENESIS_HASH
    record_hash: str = ""
    signature: str = ""

    def signed_body(self) -> dict:
        """参与哈希/签名的全部业务字段（不含链上自身哈希与签名）。"""
        return {
            "record_id": self.record_id,
            "meeting_id": self.meeting_id,
            "section": self.section,
            "motion_id": self.motion_id,
            "semantic_rev": self.semantic_rev,
            "translation_rev": self.translation_rev,
            "content_hash": self.content_hash,
            "reader_ballot": self.reader_ballot,
            "accompanied": self.accompanied,
            "attendant_id": self.attendant_id,
            "created_at": self.created_at,
            "display": self.display,
            "supplements": self.supplements,
            "prev_hash": self.prev_hash,
        }

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ReadingRecord":
        return cls(**data)


@dataclass
class ConfirmationReceipt:
    """陪同读案后签发给匿名票号的确认回执（表决范围的入场券）。"""

    receipt_id: str
    record_id: str
    meeting_id: str
    round_id: str
    motion_id: str
    semantic_rev: str
    translation_rev: str | None
    ballot_no: str
    issued_at: str
    signature: str = ""

    def scope_matches(self, *, meeting_id: str, round_id: str,
                      motion_id: str, semantic_rev: str) -> bool:
        return (self.meeting_id == meeting_id and self.round_id == round_id
                and self.motion_id == motion_id
                and self.semantic_rev == semantic_rev)

    def signing_body(self) -> dict:
        return {key: value for key, value in self.to_dict().items()
                if key != "signature"}

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ConfirmationReceipt":
        return cls(**data)


class ReadingLedger:
    """只追加的读案记录账本（内存 + 可选 JSONL 留存）。"""

    def __init__(self, signer: DeskSigner | None = None,
                 path: str | os.PathLike | None = None):
        self.signer = signer or DeskSigner()
        self.path = os.fspath(path) if path else None
        self.records: list[ReadingRecord] = []
        if self.path and os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if line:
                        self.records.append(
                            ReadingRecord.from_dict(json.loads(line)))

    def _persist(self, record: ReadingRecord) -> None:
        if not self.path:
            return
        directory = os.path.dirname(self.path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record.to_dict(), ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())

    def record_reading(self, *, meeting_id: str, section: str,
                       revision: ProposalRevision,
                       result: ResolveResult, requested_locale: str,
                       created_at: datetime | str,
                       reader_ballot: str | None = None,
                       accompanied: bool = False,
                       attendant_id: str | None = None,
                       supplements: list[SupplementNote] | None = None,
                       gender: str | None = None,
                       honorific: str | None = None,
                       record_id: str | None = None) -> ReadingRecord:
        if accompanied and not attendant_id:
            raise AgendaError("陪同阅读记录必须登记陪读书记员")
        if not accompanied:
            attendant_id = None
        created_iso = created_at.isoformat() if isinstance(created_at, datetime) \
            else str(created_at)
        basis = capture_display_basis(
            result, requested_locale=requested_locale,
            gender=gender, honorific=honorific)
        prev_hash = self.records[-1].record_hash if self.records else GENESIS_HASH
        record = ReadingRecord(
            record_id=record_id or new_opaque_id("READ"),
            meeting_id=meeting_id,
            section=section,
            motion_id=revision.motion_id,
            semantic_rev=revision.semantic_rev,
            translation_rev=revision.translation_rev,
            content_hash=revision.content_hash,
            reader_ballot=reader_ballot,
            accompanied=accompanied,
            attendant_id=attendant_id,
            created_at=created_iso,
            display=basis.to_dict(),
            supplements=[s.to_dict() for s in (supplements or [])],
            prev_hash=prev_hash,
        )
        record.record_hash = sha256_hex(canonical_json(record.signed_body()))
        record.signature = self.signer.sign(record.record_hash)
        self.records.append(record)
        self._persist(record)
        return record

    def verify_record(self, record: ReadingRecord) -> bool:
        expected_hash = sha256_hex(canonical_json(record.signed_body()))
        if not _constant_time_equal(expected_hash, record.record_hash):
            return False
        return self.signer.verify(record.record_hash, record.signature)

    def verify_chain(self) -> tuple[bool, list[str]]:
        errors: list[str] = []
        prev = GENESIS_HASH
        for index, record in enumerate(self.records):
            if record.prev_hash != prev:
                errors.append(f"{record.record_id}: 哈希链断裂（prev={record.prev_hash[:12]}）")
            if not self.verify_record(record):
                errors.append(f"{record.record_id}: 签名或内容核验失败")
            prev = record.record_hash
        return (not errors), errors

    def get(self, record_id: str) -> ReadingRecord | None:
        return next((r for r in self.records if r.record_id == record_id), None)

    def for_ballot(self, ballot_no: str) -> list[ReadingRecord]:
        return [r for r in self.records if r.reader_ballot == ballot_no]


class ReceiptBook:
    """确认回执簿：回执由议程台同一把密钥签发，可独立复验。"""

    def __init__(self, signer: DeskSigner | None = None,
                 path: str | os.PathLike | None = None):
        self.signer = signer or DeskSigner()
        self.path = os.fspath(path) if path else None
        self.receipts: dict[str, ConfirmationReceipt] = {}
        if self.path and os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if line:
                        receipt = ConfirmationReceipt.from_dict(json.loads(line))
                        self.receipts[receipt.receipt_id] = receipt

    def _persist(self, receipt: ConfirmationReceipt) -> None:
        if not self.path:
            return
        directory = os.path.dirname(self.path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(receipt.to_dict(), ensure_ascii=False) + "\n")

    def issue(self, record: ReadingRecord, *, ballot_no: str, round_id: str,
              issued_at: datetime | str,
              receipt_id: str | None = None) -> ConfirmationReceipt:
        if not record.accompanied:
            raise AgendaError(
                f"读案记录 {record.record_id} 不是陪同阅读场次，"
                "不得自动记作确认、不得签发回执")
        if record.reader_ballot and record.reader_ballot != ballot_no:
            raise AgendaError(
                f"记录 {record.record_id} 的读取票号为 {record.reader_ballot}，"
                f"不能向 {ballot_no} 签发确认回执")
        issued_iso = issued_at.isoformat() if isinstance(issued_at, datetime) \
            else str(issued_at)
        receipt = ConfirmationReceipt(
            receipt_id=receipt_id or new_opaque_id("RCP"),
            record_id=record.record_id,
            meeting_id=record.meeting_id,
            round_id=round_id,
            motion_id=record.motion_id,
            semantic_rev=record.semantic_rev,
            translation_rev=record.translation_rev,
            ballot_no=ballot_no,
            issued_at=issued_iso,
        )
        receipt.signature = self.signer.sign_object(receipt.signing_body())
        self.receipts[receipt.receipt_id] = receipt
        self._persist(receipt)
        return receipt

    def verify(self, receipt: ConfirmationReceipt) -> bool:
        return self.signer.verify_object(receipt.signing_body(),
                                          receipt.signature)

    def get(self, receipt_id: str) -> ConfirmationReceipt | None:
        return self.receipts.get(receipt_id)

    def for_scope(self, *, ballot_no: str, meeting_id: str, round_id: str,
                  motion_id: str, semantic_rev: str) -> ConfirmationReceipt | None:
        for receipt in self.receipts.values():
            if receipt.ballot_no == ballot_no and receipt.scope_matches(
                    meeting_id=meeting_id, round_id=round_id,
                    motion_id=motion_id, semantic_rev=semantic_rev) \
                    and self.verify(receipt):
                return receipt
        return None


class AgendaDesk:
    """议程台门面：一把台钥统签读案记录与回执，账本可落盘核查。"""

    def __init__(self, key: str | None = None, *,
                 ledger_path: str | os.PathLike | None = None,
                 receipts_path: str | os.PathLike | None = None):
        self.signer = DeskSigner(key)
        self.ledger = ReadingLedger(self.signer, ledger_path)
        self.receipts = ReceiptBook(self.signer, receipts_path)

    def record_reading(self, **kwargs) -> ReadingRecord:
        return self.ledger.record_reading(**kwargs)

    def confirm(self, record: ReadingRecord, *, ballot_no: str, round_id: str,
                at: datetime | str, receipt_id: str | None = None
                ) -> ConfirmationReceipt:
        return self.receipts.issue(
            record, ballot_no=ballot_no, round_id=round_id,
            issued_at=at, receipt_id=receipt_id)

    def verify_books(self) -> tuple[bool, list[str]]:
        ok, errors = self.ledger.verify_chain()
        for receipt in self.receipts.receipts.values():
            if not self.receipts.verify(receipt):
                errors.append(f"回执 {receipt.receipt_id}: 签名核验失败")
                ok = False
        # 回执引用的记录必须存在且链完整
        record_ids = {r.record_id for r in self.ledger.records}
        for receipt in self.receipts.receipts.values():
            if receipt.record_id not in record_ids:
                errors.append(f"回执 {receipt.receipt_id} 引用了不存在的读案记录")
                ok = False
        return ok, errors


def _constant_time_equal(a: str, b: str) -> bool:
    import hmac as _hmac
    return _hmac.compare_digest(a, b)
