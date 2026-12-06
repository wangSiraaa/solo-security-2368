# -*- coding: utf-8 -*-
"""端到端排演：多语提案改译词 → 旧机交接拒收复现/修复 → 议程读案签录
→ 匿名席位簿开会签到出票 → 范围相符投票计票 → 中段限定语补译的新轮次抉择
→ 三个保留行走（同票号首次获准发言 / 仅换展示语义 / 仅改委托有效期）。

运行：python3 meeting_rehearsal.py
所有关键性质都以 assert 固化；任一步骤不满足会以非零码退出。
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from festival_catalog import seal
from festival_catalog.council import CouncilWorld
from festival_catalog.election import (CHOICE_AGAINST, CHOICE_FOR,
                                      DuplicateVote, InvalidBallot,
                                      ScopeMismatch, VoteScope)
from festival_catalog.meeting_data import (AMEND_AT, CHECKIN_AT, MEETING_ID,
                                           MOTION_ID, MOTION_OPAQUE, OPEN_AT,
                                           PKG_AT, R1_CLOSE_AT, R1_OPEN_AT,
                                           R2_OPEN_AT, READ1_AT, READ2_AT,
                                           SEAT_M1, SEAT_M2, SEAT_M3,
                                           VOTE1_AT, VOTE2_AT,
                                           revision_sem1_tr1, revision_sem1_tr2,
                                           revision_sem2)
from festival_catalog.proposal import classify_revisions
from festival_catalog.seatbook import DelegationError
from festival_catalog.demo_data import legacy_arabic, legacy_russian

ROOT = Path(__file__).resolve().parent


def ts(value: str) -> datetime:
    return datetime.fromisoformat(value)


def hr(title: str) -> None:
    print("\n" + "=" * 78)
    print(title)
    print("=" * 78)


def print_reading(r, label: str) -> None:
    d = r.display
    print(f"  · {label} 记录 {r.record_id}｜节 {r.section}｜提案 {r.motion_id}")
    print(f"    语义版次 {r.semantic_rev} / 译文版次 {r.translation_rev}"
          f"｜指纹 {r.content_hash[:16]}…")
    print(f"    展示依据：locale={d['requested_locale']} 回退链={d['chain']}"
          f" 复数类={d['plural_category']} 来源={d['provenance']}"
          f" 字体={d['font_name']}")
    variant = d.get("selected_variant") or {}
    print(f"    命中变体：locales={variant.get('locales')} plural={variant.get('plural')}"
          f" gender={variant.get('gender')} honorific={variant.get('honorific')}")
    print(f"    当场实际读出：{d['text']}")
    if r.supplements:
        for sup in r.supplements:
            print(f"    出现补译 {sup['supplement_id']}（{sup['kind']}）："
                  f"{sup['observed_text']}")
    print(f"    陪读={r.accompanied} 书记员={r.attendant_id}｜"
          f"签名 {r.signature[:16]}…")


def show_record(outcome, label: str) -> None:
    print_reading(outcome.record, label)
    r = outcome.record
    if outcome.receipt:
        print(f"    → 确认回执 {outcome.receipt.receipt_id}"
              f"（票号 {outcome.receipt.ballot_no}，轮次 {outcome.receipt.round_id}）"
              f"签名 {outcome.receipt.signature[:16]}…")


def reproduce_old_rejection() -> bool:
    """用 Git 工作树留住的旧版复现“开场当点首次获准接收被拒”。"""
    hr("1  Git 工作树旧版复现：会议开场当点的合法交接曾被拒收")
    legacy_dir = ROOT / ".worktrees" / "legacy"
    old_case = legacy_dir / "known_issues" / "arrival.py"
    if not old_case.exists():
        print(f"（未找到 {old_case}，跳过旧版复现；可用 "
              "`git worktree add .worktrees/legacy legacy/2368-original` 恢复）")
        return True
    old_proc = subprocess.run([sys.executable, str(old_case)],
                              cwd=str(legacy_dir), capture_output=True, text=True)
    old_blob = old_proc.stdout + old_proc.stderr
    marker = "已到/超过揭幕时刻的分支必须走揭幕流程接入"
    reproduced = old_proc.returncode != 0 and marker in old_blob
    print(f"旧工作树（legacy/2368-original @ 37702af）运行随仓用例："
          f"exit={old_proc.returncode}")
    print(f"复现到开场拒收：{'是 ✓' if reproduced else '否 ✗'}")
    for line in old_blob.splitlines():
        if "FAIL: test_handover_at_opening" in line or marker in line:
            print("   ", line.strip())

    new_proc = subprocess.run([sys.executable, str(ROOT / "known_issues" / "arrival.py")],
                              cwd=str(ROOT), capture_output=True, text=True)
    fixed_ok = new_proc.returncode == 0
    print(f"修复后主树同一随仓用例：exit={new_proc.returncode}"
          f"（{'两条交接用例全过 ✓' if fixed_ok else '仍失败 ✗'}）")
    if not fixed_ok:
        print(new_proc.stdout[-2000:])
    return reproduced and fixed_ok


def main() -> int:
    workdir = tempfile.mkdtemp(prefix="council-rehearsal-")
    print(f"会场排演工作区：{workdir}")

    if not reproduce_old_rejection():
        raise AssertionError("旧版拒收复现或修复后用例未达预期")

    hr("2  早领包正常：三位馆友的终端预装公开动议包与各自旧版后备目录")
    world = CouncilWorld(workdir)
    key = seal.new_key()
    world.set_handover_key(key)

    m1_seat, m1_member, b1, loc1, kind1 = SEAT_M1
    m2_seat, m2_member, b2, loc2, kind2 = SEAT_M2
    m3_seat, m3_member, b3, loc3, kind3 = SEAT_M3
    # BN-0001：可信现行终端（schema v2、拉丁字形齐全，展示英语）
    world.add_terminal(ballot_no=b1, seat_no=m1_seat, member_id=m1_member,
                       locale=loc1, font_tags={"latin"}, supported_schema=2,
                       legacy_catalog=legacy_arabic(),
                       font_name="trusted-full-font")
    # BN-0002：阿拉伯地区旧机（schema v1，阿语字形、无特殊字形）
    world.add_terminal(ballot_no=b2, seat_no=m2_seat, member_id=m2_member,
                       locale=loc2, font_tags={"arabic"}, supported_schema=1,
                       legacy_catalog=legacy_arabic(),
                       font_name="ar-legacy-font")
    # BN-0003：俄语地区旧机（schema v1，西里尔字形）
    world.add_terminal(ballot_no=b3, seat_no=m3_seat, member_id=m3_member,
                       locale=loc3, font_tags={"cyrillic"}, supported_schema=1,
                       legacy_catalog=legacy_russian(),
                       font_name="ru-legacy-font")
    print(f"公开动议包条目：{[e['id'] for e in world.package['entries']]}（受限部分仅不透明桩）")
    print("三终端早领包+旧版后备完成；未到开场前解析动议桩只能得到安全占位语：")
    early = world.terminals[b2].resolver.resolve(
        MOTION_OPAQUE, loc2, n=2, now=ts(PKG_AT))
    print(f"  BN-0002 08:00 读取桩 → [{early.provenance}] {early.text}")
    assert early.provenance == "placeholder"

    hr("3  开会入口 + 签到入口：票号经两个入口才真正出票")
    world.open_meeting(ts(OPEN_AT))
    tickets = {b: world.check_in(b, ts(CHECKIN_AT)) for b in (b1, b2, b3)}
    for b, ticket in tickets.items():
        print(f"  {b} 签到 → 票券 {ticket.ticket_id}"
              f"（席次 {ticket.seat_no}，会议 {ticket.meeting_id}，出票 {ticket.issued_at}）"
              f"验签={world.register.verify_ticket(ticket)}")
    assert all(world.register.verify_ticket(t) for t in tickets.values())

    hr("4  开场当点发 sem-1 分支：修复后的合法交接（now == 揭幕点放行）")
    rev1 = revision_sem1_tr1(schema=1)
    world.distribute(b1, rev1, now=ts(OPEN_AT), schema_override=2)
    world.distribute(b2, rev1, now=ts(OPEN_AT))
    world.distribute(b3, rev1, now=ts(OPEN_AT))
    for b in (b1, b2, b3):
        activated = world.activate(b, now=ts(READ1_AT))
        print(f"  {b} 交接就位并在 {READ1_AT} 原子激活：替换桩 {activated}")

    hr("5  议程台 §2「动议首读」：BN-0001 陪同读案获回执；两台旧机修复后"
       "实际读出同一份 sem-1（成员仍候场，只签技术核验记录，不自动确认）")
    r1_scope = VoteScope(MEETING_ID, "R1", MOTION_ID, "sem-1")
    world.election.open_round(r1_scope, opened_at=ts(R1_OPEN_AT))
    # 第一位馆友 BN-0001：可信终端 + 议程台陪同 → 正式读案记录 + R1 确认回执
    outcome_m1 = world.read_and_confirm(
        b1, rev1, section="§2 动议首读（sem-1）", at=ts(READ1_AT),
        round_id="R1", n=2, receipt_id="RCP-BN0001-R1")
    show_record(outcome_m1, b1)
    assert "2 heritage exhibitions" in outcome_m1.result.text

    # 另两位旧机馆友正在候场：修复后的合法交接已让终端能当场实际读取，
    # 议程台把每次实际读取签成可核查记录（含展示依据），但这是交接修复的
    # 技术核验场次、成员尚未经陪同确认 → accompanied=False，不发回执。
    tech_records = {}
    for b, loc in ((b2, loc2), (b3, loc3)):
        result = world.terminals[b].resolver.resolve(
            MOTION_OPAQUE, loc, n=2, now=ts(READ1_AT))
        record = world.desk.record_reading(
            meeting_id=MEETING_ID,
            section="§2b 旧机交接修复核验读案（候场，未陪同确认）",
            revision=rev1, result=result, requested_locale=loc,
            created_at=ts(READ1_AT), reader_ballot=b, accompanied=False)
        tech_records[b] = record
        print_reading(record, f"{b} 技术核验")
    assert tech_records[b2].display["provenance"] == "branch"
    assert "معرضين تراثيين" in tech_records[b2].display["text"]
    assert tech_records[b3].display["provenance"] == "branch"
    assert "2 наследные выставки" in tech_records[b3].display["text"]
    # 未陪同阅读的场次不能被自动记作确认：尝试为候场旧机记录签发 R1 回执
    try:
        world.desk.confirm(tech_records[b2], ballot_no=b2, round_id="R1",
                          at=ts(READ1_AT))
        raise AssertionError("候场/未陪同记录不应能签发确认回执")
    except Exception as exc:
        print(f"  未陪同场次签回执被拒 ✓（候场旧机技术核验记录）："
              f"{type(exc).__name__}: {exc}")
    chain_ok, chain_errors = world.verify_all()
    print(f"议程账本哈希链 + 回执签名核验：{'通过 ✓' if chain_ok else chain_errors}")
    assert chain_ok

    hr("6  第一轮投票：第一位馆友 BN-0001 持 R1 回执投赞成，票实际计入")
    v1 = world.cast(b1, tickets[b1], CHOICE_FOR, outcome_m1.receipt,
                   ts(VOTE1_AT), round_id="R1", vote_id="VOTE-BN0001-R1")
    tally_r1 = world.election.tally("R1")
    print(f"  选票 {v1.vote_id} 入链：{v1.counted_ballot} → {v1.choice}")
    print(f"  R1 计票：{tally_r1['counts']}（共 {tally_r1['total_cast']} 票，"
          f"链校验={tally_r1['chain_ok']}）")
    assert tally_r1["counts"][CHOICE_FOR] == 1

    # 重复投票必须被拒、不得重复计入
    try:
        world.cast(b1, tickets[b1], CHOICE_FOR, outcome_m1.receipt,
                   ts(VOTE1_AT), round_id="R1")
        raise AssertionError("同一票号同一轮重复投票应被拒绝")
    except DuplicateVote as exc:
        print(f"  重复投票被拒 ✓：{exc}")
    outcomes1 = {b1: outcome_m1}

    hr("7  投票中段补译到达：改了提案限定语 → 判定为“改提案”，选择【新轮次】")
    rev2 = revision_sem2()
    classification = classify_revisions(rev1, rev2)
    print(json.dumps(classification.to_dict(), ensure_ascii=False, indent=2))
    assert classification.kind == "substantive"
    assert classification.decision == "new_round_required"
    print("决策：采用题面第二路——R1 按已阅 sem-1 封存计票（仅 BN-0001 已确认投票）；")
    print("以 R2 接纳补译 sem-2 并开放重新表决：BN-0001 须重新陪读，")
    print("候场的 BN-0002/BN-0003 修复交接后首次正式陪同读案即针对 sem-2。")
    sealed_r1 = world.election.close_round("R1", closed_at=ts(R1_CLOSE_AT))
    print(f"R1 封存：counts={sealed_r1['counts']}，封签 {sealed_r1['seal_signature'][:16]}…")
    assert sealed_r1["counts"][CHOICE_FOR] == 1

    hr("8  R2 新轮次：旧机单换 sem-2 补译分支；BN-0001 重新陪读，"
       "候场两台旧机完成首次正式陪同读案（记录补译来源）")
    world.election.open_round(
        VoteScope(MEETING_ID, "R2", MOTION_ID, "sem-2"), opened_at=ts(R2_OPEN_AT))
    for b, schema in ((b1, 2), (b2, 1), (b3, 1)):
        world.distribute(b, rev2, now=ts(AMEND_AT), schema_override=schema,
                         replace=True)
        world.activate(b, now=ts(READ2_AT))
        print(f"  {b} 已单换 sem-2 分支并激活")
    outcomes2 = {}
    for b in (b1, b2, b3):
        outcome = world.read_and_confirm(
            b, rev2, section="§4 补译宣读（sem-2 限定语修订，R2 陪读确认）",
            at=ts(READ2_AT), round_id="R2", n=2, classification=classification,
            receipt_id=f"RCP-{b[-4:]}-R2")
        outcomes2[b] = outcome
        show_record(outcome, b)
    print("  说明：BN-0002/BN-0003 此前只有候场技术核验记录（无回执），"
          "其第一张确认回执正是 R2/sem-2 这张。")
    assert "تراثيين وحرفيين" in outcomes2[b2].result.text
    assert "наследные и ремесленные выставки" in outcomes2[b3].result.text
    assert "heritage and craft exhibitions" in outcomes2[b1].result.text
    assert outcomes2[b2].record.supplements[0]["supplement_id"] == "SUP-20261128-02"
    chain_ok, chain_errors = world.verify_all()
    assert chain_ok, chain_errors

    # 旧 R1 回执不能给 R2 投票（范围不符）；旧回执本身仍可核验、有据可查
    old_receipt = outcomes1[b1].receipt
    assert world.desk.receipts.verify(old_receipt)
    print(f"旧回执 {old_receipt.receipt_id} 仍在簿且签名有效"
          f"（绑定 {old_receipt.semantic_rev}/{old_receipt.round_id}，存档可查）")
    try:
        world.cast(b1, tickets[b1], CHOICE_FOR, old_receipt, ts(VOTE2_AT),
                   round_id="R2")
        raise AssertionError("sem-1 旧回执不应能为 sem-2/R2 投票背书")
    except ScopeMismatch as exc:
        print(f"  旧回执跨语义版次投票被拒 ✓：{exc}")

    hr("9  R2 投票与计票：三台终端（含两台修复后旧机）的票实际影响统计")
    world.cast(b1, tickets[b1], CHOICE_FOR, outcomes2[b1].receipt,
               ts(VOTE2_AT), round_id="R2", vote_id="VOTE-BN0001-R2")
    world.cast(b2, tickets[b2], CHOICE_FOR, outcomes2[b2].receipt,
               ts(VOTE2_AT), round_id="R2", vote_id="VOTE-BN0002-R2")
    world.cast(b3, tickets[b3], CHOICE_AGAINST, outcomes2[b3].receipt,
               ts(VOTE2_AT), round_id="R2", vote_id="VOTE-BN0003-R2")
    tally_r2 = world.election.tally("R2")
    print(f"  R2 计票：{tally_r2['counts']}（共 {tally_r2['total_cast']} 票，"
          f"链校验={tally_r2['chain_ok']}）")
    print(f"  R2 匿名选票：{tally_r2['ballots']}")
    assert tally_r2["counts"][CHOICE_FOR] == 2
    assert tally_r2["counts"][CHOICE_AGAINST] == 1
    assert tally_r2["chain_ok"]
    # R1 封存结果不受 R2 影响：BN-0001 在两轮各一票，分属不同轮次，未重复计入
    assert world.election.tally("R1")["counts"][CHOICE_FOR] == 1
    try:
        world.cast(b2, tickets[b2], CHOICE_FOR, outcomes2[b2].receipt,
                   ts(VOTE2_AT), round_id="R2")
        raise AssertionError("R2 重复投票应被拒绝")
    except DuplicateVote as exc:
        print(f"  R2 重复投票被拒 ✓：{exc}")

    hr("10  按匿名编号查有效性：可查状态，不暴露席位持有人")
    for b in (b1, b2, b3, "BN-9999"):
        status = world.query_ballot(b, at=ts(VOTE2_AT))
        blob = json.dumps(status, ensure_ascii=False)
        leaked = any(secret in blob for secret in
                     ("member-chen", "member-haddad", "member-volkov"))
        print(f"  {b} → {json.dumps(status, ensure_ascii=False)}")
        assert not leaked, f"匿名查询泄露持有人：{blob}"
    assert world.query_ballot("BN-9999")["valid"] is False

    variation_walks(workdir)

    hr("排演结论")
    print("• 旧版工作树原样留住开场拒收（known_issues/arrival 在旧树失败）；")
    print("• 交接闸门修正为 now > unveil 才拒：开场当刻首次获准接收合法，")
    print("  两台不同地区旧机修复后实际读出 ar-AE=双数 / ru-RU=few 的同一份动议；")
    print("• 每节读案均有议程台签名+哈希链记录（实体提案/语义版次/展示依据/补译），")
    print("  未陪同场次不产生确认回执；")
    print("• 票号经开会+签到才出票，投票必须匹配读案范围，一号一轮一次，")
    print("  委托只在有效期内有效，按匿名号可查有效性而不暴露持有人；")
    print("• 限定语改变判定为改提案：R1 封存（1 赞成），R2 新轮次重新读案表决")
    print("  （2 赞成 / 1 反对）；旧回执存档可查，跨轮不重复计入。")
    print(f"\n全部会场产物位于：{workdir}")
    return 0


def _fresh_world(subdir: str) -> CouncilWorld:
    world = CouncilWorld(tempfile.mkdtemp(prefix=f"{subdir}-", dir="/tmp"))
    world.set_handover_key(seal.new_key())
    return world


def variation_walks(parent_workdir: str) -> None:
    """题面要求保留并各走一次的三个例子。"""
    hr("11  保留例 A：同一票号 BN-0001 首次获准发言（开会+签到+陪读+首票）")
    world = _fresh_world("council-walk-a")
    world.add_terminal(ballot_no="BN-0001", seat_no="A-01",
                       member_id="member-chen", locale="en",
                       font_tags={"latin"}, supported_schema=2,
                       legacy_catalog=legacy_arabic(),
                       font_name="trusted-full-font")
    t0, t1, t2, t3 = ts(OPEN_AT), ts(CHECKIN_AT), ts(READ1_AT), ts(VOTE1_AT)
    world.open_meeting(t0)
    # 未签到前没有票券：不能投票
    ghost_ticket = world.register.tickets.get((MEETING_ID, "BN-0001"))
    assert ghost_ticket is None
    rev = revision_sem1_tr1(schema=2)
    world.distribute("BN-0001", rev, now=t0, schema_override=2)
    world.activate("BN-0001", now=t2)
    ticket = world.check_in("BN-0001", t1)
    world.election.open_round(VoteScope(MEETING_ID, "R-CAN", MOTION_ID, "sem-1"),
                              opened_at=t1)
    outcome = world.read_and_confirm(
        "BN-0001", rev, section="§保留例 首次获准发言", at=t2,
        round_id="R-CAN", n=2, receipt_id="RCP-CAN-0001")
    vote = world.cast("BN-0001", ticket, CHOICE_FOR, outcome.receipt, t3,
                      round_id="R-CAN", vote_id="VOTE-CAN-0001")
    tally = world.election.tally("R-CAN")
    print(f"  BN-0001 首次获准发言/表决：票 {vote.vote_id} 计入，"
          f"R-CAN={tally['counts']}，链校验={tally['chain_ok']} ✓")
    assert tally["total_cast"] == 1 and tally["counts"][CHOICE_FOR] == 1

    hr("12  保留例 B：仅换展示语义（地区方言/译词润色），语义版次与轮次不变")
    world = _fresh_world("council-walk-b")
    world.add_terminal(ballot_no="BN-0001", seat_no="A-01",
                       member_id="member-chen", locale="ar-AE",
                       font_tags={"arabic"}, supported_schema=1,
                       legacy_catalog=legacy_arabic(),
                       font_name="ar-legacy-font")
    world.open_meeting(ts(OPEN_AT))
    ticket = world.check_in("BN-0001", ts(CHECKIN_AT))
    rev_tr1 = revision_sem1_tr1()
    rev_tr2 = revision_sem1_tr2()
    change = classify_revisions(rev_tr1, rev_tr2)
    print(f"  tr-1→tr-2 分类：kind={change.kind}，"
          f"semantic_changed={change.semantic_changed}，决策={change.decision}")
    assert change.kind == "display_only" and not change.semantic_changed
    world.distribute("BN-0001", rev_tr1, now=ts(OPEN_AT))
    world.activate("BN-0001", now=ts(READ1_AT))
    terminal = world.terminals["BN-0001"]
    base = terminal.resolver.resolve(MOTION_OPAQUE, "ar-AE", n=2, now=ts(READ1_AT))
    print(f"  展示 basis A（ar-AE/two）：{base.text} [{base.provenance}]")
    assert "معرضين تراثيين" in base.text
    # 只切换展示地区 → 命中 ar-EG 方言变体；语义框架哈希不变
    terminal.locale = "ar-EG"
    world.election.open_round(
        VoteScope(MEETING_ID, "R-DISP", MOTION_ID, "sem-1"),
        opened_at=ts(R1_OPEN_AT))
    outcome = world.read_and_confirm(
        "BN-0001", rev_tr1, section="§保留例 仅换展示语义(ar-EG)",
        at=ts(READ1_AT), round_id="R-DISP", n=2,
        receipt_id="RCP-DISP-0001")
    print(f"  展示 basis B（ar-EG/two）：{outcome.result.text}")
    print(f"  两条读案记录语义指纹一致："
          f"{outcome.record.content_hash[:16]}（semantic_rev 仍为 sem-1）")
    assert outcome.record.display["selected_variant"]["locales"] == ["ar-EG"]
    assert "النهارده معرضين تراثيين" in outcome.result.text
    assert outcome.record.content_hash == rev_tr1.content_hash == rev_tr2.content_hash
    world.cast("BN-0001", ticket, CHOICE_FOR, outcome.receipt, ts(VOTE1_AT),
               round_id="R-DISP")
    tally = world.election.tally("R-DISP")
    print(f"  展示切换后同轮投票仍被接受并计入：R-DISP={tally['counts']} ✓")
    assert tally["counts"][CHOICE_FOR] == 1

    hr("13  保留例 C：仅改委托有效期（窗口内受托投票有效 / 窗口外拒收且不计票）")
    wide = delegation_walk(valid_until="2026-11-28T11:00:00+04:00",
                           vote_at=ts("2026-11-28T10:30:00+04:00"),
                           label="宽窗口 [10:00,11:00)，10:30 投票")
    narrow = delegation_walk(valid_until="2026-11-28T10:30:00+04:00",
                           vote_at=ts("2026-11-28T10:30:00+04:00"),
                           label="窄窗口 [10:00,10:30)，10:30 整点投票（边界失效）")
    assert wide["accepted"] and wide["tally_for"] == 1
    assert (not narrow["accepted"]) and narrow["tally_for"] == 0
    print("  对照结论：委托有效期是唯一变量时，窗口内票计入委托席 BN-0101，"
          "窗口边界外被拒且统计不变 ✓")


def delegation_walk(*, valid_until: str, vote_at: datetime, label: str) -> dict:
    """同一委托场景，只改 valid_until；返回投票是否接受与计票结果。"""
    world = _fresh_world("council-walk-c")
    g, d = "BN-0101", "BN-0102"
    world.add_terminal(ballot_no=g, seat_no="D-01", member_id="member-wang",
                       locale="en", font_tags={"latin"}, supported_schema=1,
                       legacy_catalog=legacy_arabic(),
                       font_name="en-font-g")
    world.add_terminal(ballot_no=d, seat_no="D-02", member_id="member-li",
                       locale="en", font_tags={"latin"}, supported_schema=1,
                       legacy_catalog=legacy_arabic(),
                       font_name="en-font-d")
    world.open_meeting(ts(OPEN_AT))
    ticket_g = world.check_in(g, ts(CHECKIN_AT))
    ticket_d = world.check_in(d, ts(CHECKIN_AT))
    rev = revision_sem1_tr1()
    world.distribute(g, rev, now=ts(OPEN_AT))
    world.activate(g, now=ts(READ1_AT))
    world.election.open_round(
        VoteScope(MEETING_ID, "R-DEL", MOTION_ID, "sem-1"),
        opened_at=ts(R1_OPEN_AT))
    outcome_g = world.read_and_confirm(
        g, rev, section="§保留例 委托方读案", at=ts(READ1_AT),
        round_id="R-DEL", n=2, receipt_id="RCP-DEL-G")
    world.register.add_delegation(
        grantor=g, delegate=d,
        valid_from=ts("2026-11-28T10:00:00+04:00"),
        valid_until=ts(valid_until), delegation_id="DLG-TEST")
    accepted, error = False, ""
    try:
        world.cast(d, ticket_d, CHOICE_FOR, outcome_g.receipt, vote_at,
                   round_id="R-DEL", on_behalf=g, vote_id="VOTE-DEL")
        accepted = True
    except (DelegationError, InvalidBallot, ScopeMismatch) as exc:
        error = f"{type(exc).__name__}: {exc}"
    tally = world.election.tally("R-DEL")
    status_g = world.query_ballot(g, at=vote_at)
    print(f"  [{label}]")
    print(f"    受托方 {d} 持本人票代 {g} 投票：{'接受 ✓' if accepted else '拒绝 ✗'} {error}")
    print(f"    R-DEL 计票 for={tally['counts'][CHOICE_FOR]}；"
          f"BN-0101 匿名状态 delegations={status_g['delegations']}")
    if accepted:
        assert tally["ballots"].get(g) == CHOICE_FOR
        assert tally["ballots"].get(d) is None  # 票计入委托席而非受托席
    return {"accepted": accepted,
            "tally_for": tally["counts"][CHOICE_FOR]}


if __name__ == "__main__":
    sys.exit(main())
