#!/usr/bin/env bash
# 一键核查：全部单元/场景测试 + 两套端到端排演 + 旧工作树拒收复现。
set -euo pipefail
cd "$(dirname "$0")"

echo "== 1/4 全部测试（含旧工作树复现与会场端到端场景） =="
python3 -m unittest discover -s tests -v

echo "== 2/4 文化节目录原始排演 =="
python3 rehearsal.py >/tmp/festival-rehearsal-check.log
tail -n 6 /tmp/festival-rehearsal-check.log

echo "== 3/4 会议治理排演（读案记录/席位簿/新轮次表决/三个保留行走） =="
python3 meeting_rehearsal.py >/tmp/meeting-rehearsal-check.log
tail -n 12 /tmp/meeting-rehearsal-check.log

echo "== 4/4 随仓交接用例（主树修复后应 OK） =="
python3 known_issues/arrival.py

echo
echo "全部核查通过。旧版拒收仍可在 Git 工作树复现："
echo "  python3 .worktrees/legacy/known_issues/arrival.py   # 预期 1 个 failure"
