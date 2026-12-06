# -*- coding: utf-8 -*-
"""会场合成动议数据（教学虚构）：同一实体提案的语义版次与多语译文。

时间线（与 meeting_rehearsal.py 对应，均为虚构场次）：
  08:00 旧设备早领公开包+旧版后备目录（正常）；
  10:00 会议开场 == 动议 sem-1 揭幕/发分支点（旧机当点首次获准接收）；
  10:20 投票中段补到 SUP-02：译文把限定语 theme 从 heritage 改为
         heritage_and_craft（改提案）→ sem-2，开新轮次；
  另有 sem-1/tr-2 仅润色译词的版本，用于“只换展示语义”的对照行走。
"""

from __future__ import annotations

from .catalog import build_branch_payload
from . import seal
from .proposal import ProposalRevision, SemanticFrame

MOTION_CATALOG_ID = "council-motion-2026-1128"
MOTION_KEY_ID = "key-council-motion-a"
MOTION_OPAQUE = "mot-4d2a91c7e5"
MOTION_ENTRY_ID = "motion.heritage_opening"
MOTION_ID = "MOT-2368-HERITAGE"
MEETING_ID = "MTG-2026-1128-01"

PKG_AT = "2026-11-28T08:00:00+04:00"        # 早领包
OPEN_AT = "2026-11-28T10:00:00+04:00"       # 开会/开场发分支（= sem-1 unveil）
CHECKIN_AT = "2026-11-28T10:01:00+04:00"
READ1_AT = "2026-11-28T10:03:00+04:00"      # 首轮陪同读案
R1_OPEN_AT = "2026-11-28T10:05:00+04:00"
VOTE1_AT = "2026-11-28T10:08:00+04:00"      # 第一位馆友（BN-0001）首票
AMEND_AT = "2026-11-28T10:20:00+04:00"      # 中段补译送达 / sem-2 发分支
R2_OPEN_AT = "2026-11-28T10:20:00+04:00"
READ2_AT = "2026-11-28T10:25:00+04:00"      # 新轮次重新陪同读案
VOTE2_AT = "2026-11-28T10:30:00+04:00"
R1_CLOSE_AT = "2026-11-28T10:21:00+04:00"

# 三位馆友的匿名票号与席次（持有人身份只存在于席位簿私存侧）
SEAT_M1 = ("A-01", "member-chen", "BN-0001", "en", "full")
SEAT_M2 = ("B-02", "member-haddad", "BN-0002", "ar-AE", "ar-old")
SEAT_M3 = ("C-03", "member-volkov", "BN-0003", "ru-RU", "ru-old")

# ---------------------------------------------------------------- 公开桩
MOTION_EMBARGO = {
    "id": MOTION_ENTRY_ID,
    "embargo": {
        "opaque_id": MOTION_OPAQUE,
        "unveil_at": OPEN_AT,
        "key_id": MOTION_KEY_ID,
    },
    "safe_placeholders": [
        {"locales": ["ar"], "rtl": True,
         "text": "سيُعلن نصّ الاقتراح في جلسة الافتتاح"},
        {"locales": ["ru"],
         "text": "Текст предложения будет объявлен на открытии"},
        {"locales": ["en"],
         "text": "The motion text will be announced at the opening session"},
    ],
}

# --------------------------------------------- sem-1 / tr-1：开场初版多语动议
MOTION_ENTRY_SEM1_TR1 = {
    "id": MOTION_ENTRY_ID,
    "variants": [
        {"locales": ["ar-AE"], "plural": "two", "rtl": True,
         "text": "نفتتح اليوم معرضين تراثيين بحضوركم"},
        {"locales": ["ar-EG"], "plural": "two", "rtl": True,
         "text": "نفتتح النهارده معرضين تراثيين بحضوركم"},
        {"locales": ["ar"], "plural": "one", "rtl": True,
         "text": "نفتتح اليوم معرضاً تراثياً بحضوركم"},
        {"locales": ["ar"], "plural": "few", "rtl": True,
         "text": "نفتتح اليوم {n} معارض تراثية بحضوركم"},
        {"locales": ["ar"], "plural": "many", "rtl": True,
         "text": "نفتتح اليوم معارض تراثية كثيرة بحضوركم"},
        {"locales": ["ru"], "plural": "one",
         "text": "Сегодня мы открываем наследную выставку в вашем присутствии"},
        {"locales": ["ru"], "plural": "few",
         "text": "Сегодня мы открываем {n} наследные выставки в вашем присутствии"},
        {"locales": ["ru"], "plural": "many",
         "text": "Сегодня мы открываем множество наследных выставок в вашем присутствии"},
        {"locales": ["en"], "plural": "one",
         "text": "Today we open the heritage exhibition with you"},
        {"locales": ["en"], "plural": "other",
         "text": "Today we open the {n} heritage exhibitions with you"},
    ],
    "fallback": "gala.opening_note",
}

# ----------------------------- sem-1 / tr-2：仅润色译词（限定语不变）的对照版
MOTION_ENTRY_SEM1_TR2 = {
    "id": MOTION_ENTRY_ID,
    "variants": [
        {"locales": ["ar-AE"], "plural": "two", "rtl": True,
         "text": "نفتتح اليوم معرضَي التراث بحضوركم الكريم"},
        {"locales": ["ar"], "plural": "one", "rtl": True,
         "text": "نفتتح اليوم معرض التراث بحضوركم الكريم"},
        {"locales": ["ar"], "plural": "few", "rtl": True,
         "text": "نفتتح اليوم {n} معارض التراث بحضوركم الكريم"},
        {"locales": ["ru"], "plural": "few",
         "text": "Сегодня мы торжественно открываем {n} наследные выставки вместе с вами"},
        {"locales": ["en"], "plural": "other",
         "text": "Today we hereby open the {n} heritage exhibitions in your presence"},
        {"locales": ["en"], "plural": "one",
         "text": "Today we hereby open the heritage exhibition in your presence"},
    ],
    "fallback": "gala.opening_note",
}

# ----------------------------- sem-2：中段补译，限定语 heritage→heritage_and_craft
MOTION_ENTRY_SEM2 = {
    "id": MOTION_ENTRY_ID,
    "variants": [
        {"locales": ["ar-AE"], "plural": "two", "rtl": True,
         "text": "نفتتح اليوم معرضين تراثيين وحرفيين بحضوركم"},
        {"locales": ["ar"], "plural": "one", "rtl": True,
         "text": "نفتتح اليوم معرضاً تراثياً وحرفياً بحضوركم"},
        {"locales": ["ar"], "plural": "few", "rtl": True,
         "text": "نفتتح اليوم {n} معارض تراثية وحرفية بحضوركم"},
        {"locales": ["ar"], "plural": "many", "rtl": True,
         "text": "نفتتح اليوم معارض تراثية وحرفية كثيرة بحضوركم"},
        {"locales": ["ru"], "plural": "one",
         "text": "Сегодня мы открываем наследную и ремесленную выставку в вашем присутствии"},
        {"locales": ["ru"], "plural": "few",
         "text": "Сегодня мы открываем {n} наследные и ремесленные выставки в вашем присутствии"},
        {"locales": ["ru"], "plural": "many",
         "text": "Сегодня мы открываем множество наследных и ремесленных выставок"},
        {"locales": ["en"], "plural": "one",
         "text": "Today we open the heritage and craft exhibition with you"},
        {"locales": ["en"], "plural": "other",
         "text": "Today we open the {n} heritage and craft exhibitions with you"},
    ],
    "fallback": "gala.opening_note",
}


def frame_sem1() -> SemanticFrame:
    return SemanticFrame(
        motion_id=MOTION_ID, action="open", target="heritage_exhibition",
        qualifiers={"theme": "heritage", "audience_presence": "members_present"})


def frame_sem2() -> SemanticFrame:
    # 唯一的实质变化：提案限定语 theme 由“遗产”扩为“遗产与手作”
    return SemanticFrame(
        motion_id=MOTION_ID, action="open", target="heritage_exhibition",
        qualifiers={"theme": "heritage_and_craft",
                    "audience_presence": "members_present"})


def revision_sem1_tr1(*, schema: int = 1) -> ProposalRevision:
    return ProposalRevision(
        motion_id=MOTION_ID, semantic_rev="sem-1", translation_rev="tr-1",
        frame=frame_sem1(), entry=MOTION_ENTRY_SEM1_TR1,
        unveil_at=OPEN_AT, branch_schema=schema,
        change_note="开场初版多语动议（ar-AE/ru-RU/en）")


def revision_sem1_tr2() -> ProposalRevision:
    return ProposalRevision(
        motion_id=MOTION_ID, semantic_rev="sem-1", translation_rev="tr-2",
        frame=frame_sem1(), entry=MOTION_ENTRY_SEM1_TR2,
        unveil_at=OPEN_AT, branch_schema=1,
        change_note="仅润色译词：措辞/敬语调整，限定语与语义框架不变")


def revision_sem2() -> ProposalRevision:
    return ProposalRevision(
        motion_id=MOTION_ID, semantic_rev="sem-2", translation_rev="tr-1",
        frame=frame_sem2(), entry=MOTION_ENTRY_SEM2,
        unveil_at=AMEND_AT, branch_schema=1,
        supplement_id="SUP-20261128-02", parent_semantic_rev="sem-1",
        change_note="投票中段补译：限定语 theme 改为 heritage_and_craft")


def build_motion_token(revision: ProposalRevision, key: str) -> bytes:
    """把一个提案版次编制成密封分支令牌（交接给获准终端）。"""
    payload = build_branch_payload(
        catalog_id=MOTION_CATALOG_ID,
        schema_version=revision.branch_schema,
        unveil_at=revision.unveil_at,
        branch_entries=[revision.entry],
        supersedes=[MOTION_OPAQUE])
    return seal.seal(payload, key)
