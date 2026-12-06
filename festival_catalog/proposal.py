# -*- coding: utf-8 -*-
"""实体提案、语义版次与“换词形 / 改提案”的判定。

一张多语提案会在会议期间收到修改译文。系统把版本拆成两条轴：

* **语义版次 ``semantic_rev``**：由规范化语义框架 ``SemanticFrame``
  （动作 action、对象 target、全部限定语 qualifiers）的内容哈希决定。
  只要提案的限定语（范围、对象修饰、效力条件等）发生变化，框架哈希就变，
  语义版次必须递增——这是“改提案”，旧轮次的读案与表决范围不再覆盖新文本，
  必须开新轮次、重新陪同读案、重新出票表决。
* **译文/展示版次 ``translation_rev``**：同一语义框架下的表层译文修订
  （润色、换地区方言变体、复数代入、字形/排版差异、展示语种切换）。
  框架哈希不变、``semantic_rev`` 不变——这是“换词形”，
  仍在表决同一件事，当前轮次与既有回执继续有效。

判定完全基于可复算的框架哈希，不依赖文本相似度，因此“怎样区分”是可核查的。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from .signing import canonical_json, sha256_hex

CHANGE_INITIAL = "initial"
CHANGE_DISPLAY_ONLY = "display_only"     # 仅换词形/展示语义
CHANGE_SUBSTANTIVE = "substantive"        # 改了提案限定语

DECISION_SAME_ROUND = "same_round"                # 同一语义版次：原轮次继续
DECISION_NEW_ROUND = "new_round_required"         # 新语义版次：须开新轮次


@dataclass(frozen=True)
class SemanticFrame:
    """提案的规范化语义骨架。qualifiers 即“限定语”，键有序参与哈希。"""

    motion_id: str
    action: str                       # 提案动作，如 open / amend / authorize
    target: str                       # 动作对象，如 heritage_exhibition
    qualifiers: dict[str, str] = field(default_factory=dict)

    def canonical(self) -> bytes:
        return canonical_json({
            "motion_id": self.motion_id,
            "action": self.action,
            "target": self.target,
            "qualifiers": dict(sorted(self.qualifiers.items())),
        })

    @property
    def content_hash(self) -> str:
        """语义指纹：框架任何一个限定语改变都会改变它。"""
        return sha256_hex(self.canonical())


@dataclass
class ProposalRevision:
    """提案的一个可分发版本：语义版次 + 译文展示版次 + 目录条目。"""

    motion_id: str                    # 实体提案 ID（跨版次不变）
    semantic_rev: str                 # 语义版次，如 sem-1 / sem-2
    translation_rev: str              # 译文展示版次，如 tr-1 / tr-ar-02
    frame: SemanticFrame
    entry: dict                       # 可交给 Resolver 的目录条目（多语变体）
    unveil_at: str                    # 该版分支的交接/揭幕时刻（ISO）
    branch_schema: int                # 分支载荷 schema（旧机为 1）
    supplement_id: str | None = None  # 若为中途补译，补译编号
    parent_semantic_rev: str | None = None
    change_note: str = ""

    @property
    def content_hash(self) -> str:
        return self.frame.content_hash

    def scope(self) -> tuple[str, str]:
        """表决范围锚点：实体提案 + 语义版次（不含展示版次）。"""
        return self.motion_id, self.semantic_rev


@dataclass
class QualifierChange:
    key: str
    old: str | None
    new: str | None


@dataclass
class ChangeClassification:
    kind: str
    old_semantic_rev: str
    new_semantic_rev: str
    semantic_changed: bool
    changed_qualifiers: list[QualifierChange]
    decision: str
    reason: str

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "old_semantic_rev": self.old_semantic_rev,
            "new_semantic_rev": self.new_semantic_rev,
            "semantic_changed": self.semantic_changed,
            "changed_qualifiers": [
                {"key": q.key, "old": q.old, "new": q.new}
                for q in self.changed_qualifiers],
            "decision": self.decision,
            "reason": self.reason,
        }


def classify_revisions(old: ProposalRevision,
                       new: ProposalRevision) -> ChangeClassification:
    """比较两个提案版本，判定是“换词形”还是“改提案”。

    以 SemanticFrame 的规范哈希为准：哈希相同即展示层变更；
    哈希不同则逐一定位变化的限定语。
    """
    if old.motion_id != new.motion_id:
        raise ValueError(
            f"不能比较不同实体提案：{old.motion_id} ≠ {new.motion_id}")

    old_q = old.frame.qualifiers
    new_q = new.frame.qualifiers
    changes: list[QualifierChange] = []
    for key in sorted(set(old_q) | set(new_q)):
        if old_q.get(key) != new_q.get(key):
            changes.append(QualifierChange(key, old_q.get(key), new_q.get(key)))

    if old.content_hash == new.content_hash:
        if changes:  # 理论上不会发生：哈希覆盖全部限定语
            raise RuntimeError("语义哈希相同但限定语不同，规范化不一致")
        return ChangeClassification(
            kind=CHANGE_DISPLAY_ONLY,
            old_semantic_rev=old.semantic_rev,
            new_semantic_rev=new.semantic_rev,
            semantic_changed=False,
            changed_qualifiers=[],
            decision=DECISION_SAME_ROUND,
            reason=(
                f"语义框架哈希一致（{old.content_hash[:12]}…）：动作/对象/全部限定语"
                "未变，差异只在译文措辞、地区变体、复数代入或字形展示；"
                f"semantic_rev 保持 {old.semantic_rev}，仅 translation_rev 可更新，"
                "仍属同一件提案，当前表决轮次与已签回执继续有效。"))

    detail = "、".join(f"{c.key}: {c.old!r}→{c.new!r}" for c in changes) or "框架结构"
    return ChangeClassification(
        kind=CHANGE_SUBSTANTIVE,
        old_semantic_rev=old.semantic_rev,
        new_semantic_rev=new.semantic_rev,
        semantic_changed=True,
        changed_qualifiers=changes,
        decision=DECISION_NEW_ROUND,
        reason=(
            f"语义框架哈希变化（{old.content_hash[:12]}…→{new.content_hash[:12]}…）："
            f"提案限定语发生改变（{detail}），属于改提案而非换词形；"
            f"语义版次 {old.semantic_rev}→{new.semantic_rev}，"
            "旧轮次封存，须以新轮次接纳补译并重新陪同读案、重新表决。"))


class ProposalRegistry:
    """同一实体提案的全部版次登记处（议程台编制、会场引用）。"""

    def __init__(self) -> None:
        self._revisions: dict[str, list[ProposalRevision]] = {}

    def add(self, revision: ProposalRevision) -> ProposalRevision:
        self._revisions.setdefault(revision.motion_id, []).append(revision)
        return revision

    def revisions(self, motion_id: str) -> list[ProposalRevision]:
        return list(self._revisions.get(motion_id, []))

    def latest(self, motion_id: str) -> ProposalRevision:
        items = self._revisions.get(motion_id)
        if not items:
            raise KeyError(f"未登记的实体提案 {motion_id}")
        return items[-1]

    def get(self, motion_id: str, semantic_rev: str) -> ProposalRevision:
        for rev in self._revisions.get(motion_id, []):
            if rev.semantic_rev == semantic_rev:
                return rev
        raise KeyError(f"提案 {motion_id} 没有语义版次 {semantic_rev}")

    def classify_latest_change(self, motion_id: str) -> ChangeClassification | None:
        items = self.revisions(motion_id)
        if len(items) < 2:
            return None
        return classify_revisions(items[-2], items[-1])
