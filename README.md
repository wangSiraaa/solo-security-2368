# 文化节离线导览：多语发布目录安全编制与本地排演

一套可离线运行的多语导览目录系统。路线选择：**公开包只发模板与安全占位语，
受限台词在揭幕时由获准终端领取密封分支并原子接入**（题目二选一中的第二路）。

## 模块

| 文件 | 职责 |
| --- | --- |
| `plurals.py` | CLDR 风格复数规则：数字 2 在阿语走 `two`、俄语走 `few`；locale 回退链 |
| `seal.py` | 受限分支的对称密封/启封（nonce + HMAC + 计数密钥流，教学级 AEAD 模型） |
| `catalog.py` | 公开包/分支载荷编制、变体打分（地区/复数/性别/敬语）、后备索引 |
| `devices.py` | 教学手机与字体字形能力模型（阿语机/俄语机/离线复刻机） |
| `client.py` | 本地存储（原子落盘）、解析器（分支→公开→后备→旧版→安全行）、接入/还原/换版；含开场当刻交接边界修复 |
| `subtitles.py` | 字幕席：行宽折行、句读断句、RTL 方向隔离、连播单排版 |
| `demo_data.py` | 合成文案与两台旧机各自的旧版后备目录（全部虚构） |
| `signing.py` | 规范 JSON + HMAC-SHA256 签名器与不透明编号（读案记录/回执/票券/选票共用） |
| `proposal.py` | 实体提案、语义框架指纹、语义版次/译文版次双轴与“换词形 vs 改提案”判定 |
| `meeting_data.py` | 会场合成动议：sem-1 初版、sem-1/tr-2 润色版、sem-2 限定语补译与时间线 |
| `agenda.py` | 议程台：每节读案记录（签名+哈希链）、语言展示依据、补译注记、陪同确认回执 |
| `seatbook.py` | 席位簿：席次/私密持有人/匿名票号、委托期、开会与签到入口出票、匿名有效性视图 |
| `election.py` | 轮次表决：范围相符校验、委托投票、一号一轮一次去重、选票哈希链与计票 |
| `council.py` | `CouncilWorld` 门面：把目录交接解析、议程签录、席位簿与计票装配成一条链 |
| `rehearsal.py` | 文化节目录端到端排演：编制→审计→两机排演→揭幕→还原→换版→离线复演 |
| `meeting_rehearsal.py` | 会场治理端到端排演：旧树拒收复现→交接修复→读案签录→出票表决→补译新轮次→三个保留行走 |
| `tests/test_festival.py` | 23 项目录单元测试（安全性质 + 解析 + 排版） |
| `tests/test_*.py` | 50 项会场治理测试（语义判定/签录链/席位委托/计票/交接回归/工作树复现/端到端场景） |
| `known_issues/arrival.py` | 随仓交接用例：获准兼容终端在提前时刻与**开场当刻**交接都必须成功 |
| `.worktrees/legacy/` | 用 `git worktree` 留住的修复前旧版（分支 `legacy/2368-original` @ 37702af） |

## 关键安全性质

1. 受限条目在公开包中只是**不透明桩**：随机 ID、揭幕时刻、安全占位语；
   不含词根、不含变体数量，`gala.reveal` 这类真实键不进入任何公开材料。
2. **后备索引只收录公开词根**，受限条目不占索引键也不作为索引值，
   无法借后备索引识别未公开句子的词根。
3. 分支载荷经密钥密封并做完整性校验；未获准终端无密钥（或持错密钥、
   篡改令牌）一律无法启封，接入失败时本地状态保持不变。
4. 接入只做“就位”，到揭幕时刻才原子激活；激活前任何数量（0..200 已覆盖测试）
   与地区枚举都只返回占位语。
5. 模式版本闸门：只支持 schema v1 的旧机拒绝 v2 分支，需单换 v1 兼容版。
6. 解析链每一步带来源标注（`branch/public/fallback/legacy/placeholder/safe`），
   字幕席可直接核对“哪句获准、哪句改用安全表达”。

## 运行

```bash
bash run_checks.sh                          # 一键：全部测试 + 两套排演 + 交接用例

python3 -m unittest discover -s tests -v    # 全部 73 项测试（也可 python3 -m unittest discover）
python3 -m unittest tests.test_festival -v  # 原目录 23 项
python3 -m unittest tests.test_council_scenario -v   # 会场治理端到端场景

python3 rehearsal.py                        # 文化节目录端到端排演
python3 meeting_rehearsal.py                # 会议读案/席位/表决全流程排演
python3 known_issues/arrival.py             # 交接随仓用例（主树修复后 2/2 通过）
```

## 会议治理场景（多语提案改译词，两位旧机馆友是否还在表决同一件事）

本仓在目录安全机制之上新增了一层可核查的会议治理流程，全部为虚构教学数据。

### 1. Git 工作树留住旧版，随仓用例复现开场拒收

- 初始材料提交 `37702af` 同时保存在分支 `legacy/2368-original` 与工作树
  `.worktrees/legacy/`（`git worktree list` 可查）。
- 旧版 `Store.install_branch` 的闸门是 `now >= unveil_at`：会议开场
  （`now == 揭幕点`，分支此时才首次下发、旧机此时才首次获准接收）会被
  误判为“已到/超过揭幕时刻”而拒收。在旧工作树运行随仓用例可稳定复现：

  ```bash
  python3 .worktrees/legacy/known_issues/arrival.py   # test_handover_at_opening FAIL
  ```

  `tests/test_legacy_worktree_repro.py` 会自动运行该子进程并断言旧版确实
  抛出 `已到/超过揭幕时刻的分支必须走揭幕流程接入`，同时断言主树已修复、
  同一用例通过。
- **修复**（`festival_catalog/client.py`）：交接就位闸门改为
  `now > unveil_at` 才拒绝——开场当刻（相等）的合法交接放行；严格迟到仍拒。
  核验逻辑抽为 `_match_branch`（先全量核验再动状态），并新增
  `replace_branch` 支持“单换版本”在一次落盘内撤旧接新。修复后
  `known_issues/arrival.py` 两条用例（提前交接 / 开场当刻交接）全过，
  两台不同地区旧机随即计算出当场实际读取：`ar-AE n=2 → two` 双数句、
  `ru-RU n=2 → few` 句（见 `meeting_rehearsal.py` 第 4–5 节输出）。

### 2. 换词形与改提案的判定（可复算，不看文本相似度）

版本拆两条轴（`proposal.py`）：

- **语义版次 `semantic_rev`** 由规范化语义框架 `SemanticFrame`
  （动作 / 对象 / 全部限定语）的 SHA-256 指纹决定。
- **译文展示版次 `translation_rev`** 记录同一语义下的表层译文修订。

| 变化 | 框架哈希 | semantic_rev | 判定 | 表决含义 |
| --- | --- | --- | --- | --- |
| 润色译词、地区方言（ar-AE↔ar-EG）、复数代入、字形/排版、展示语种 | 不变 | 不变 | `display_only` 换词形 | 仍是同一件提案，原轮次与回执继续有效（决策 `same_round`） |
| 任一限定语值改变（本场景：`theme: heritage → heritage_and_craft`，补译 `SUP-20261128-02`） | 改变 | `sem-1 → sem-2` | `substantive` 改提案 | 旧轮次封存，必须开新轮次、重新陪同读案、重新回执表决（`new_round_required`） |

### 3. 议程台读案记录与确认回执（`agenda.py`）

每节、每台实际读取的终端都签出 `ReadingRecord`，含：实体提案 ID
（`MOT-2368-HERITAGE`）、语义版次/译文版次与框架指纹、`DisplayBasis`
（请求 locale、回退链 `ar-AE→ar→en`、复数类别、性别/敬语、命中变体声明、
`provenance` 与完整 trace、字体名、译文哈希）、当场出现的补译
`SupplementNote`、陪读书记员与时间。记录用台钥 HMAC 签名并串 SHA-256 哈希链，
可落盘 JSONL，`AgendaDesk.verify_books()` 独立复验签名与链完整性。

**未陪同阅读的场次不能被自动记作确认**：只有 `accompanied=True` 且登记
书记员的记录才能换发 `ConfirmationReceipt`；候场旧机的技术核验记录、
广播宣读记录均为 `accompanied=False`，签回执直接抛 `AgendaError`。

### 4. 席位簿与匿名表决（`seatbook.py` / `election.py`）

- 席位簿私存 `席次 ↔ 持有人 member_id ↔ 匿名票号`；对外
  `public_status(票号)` 与 `Election.ballot_status(票号)` 只返回有效性、
  席次、出票/签到、委托状态与各轮投票状态，**不含持有人身份**
  （测试断言序列化结果中无 member 标识）。
- 票号不是预存即有效：必须先 `open_meeting`（开会入口）再 `check_in`
  （签到入口），席位簿才签名签发 `BallotTicket`；投票时验票。
- 回执绑定 `(会议, 轮次, 实体提案, 语义版次, 票号)`；计票处逐字段比对，
  读 sem-1 的回执不能给 sem-2 轮次背书（`ScopeMismatch`）。
- 委托 `Delegation(grantor→delegate, [valid_from, valid_until))`
  为左闭右开区间；受托方持本人票以 `on_behalf=委托票号` 投票，
  票计入委托席匿名号；窗口外或受托方不符一律拒收。
- 每个匿名票号每轮至多一票、回执不可复用；重复投票抛 `DuplicateVote`
  且不改变计票；选票入哈希链并签名，`tally()` 返回按匿名号的结果与
  链校验。轮次可 `close_round` 封存（带封签）。

### 5. 中段补译的抉择（本仓选择第二路：新轮次）

投票中段到达改了限定语的补译（第一位馆友 BN-0001 已有 R1/sem-1 确认回执
并投赞成；BN-0002 ar-AE 旧机、BN-0003 ru-RU 旧机已签到但仍候场）。

- 若选第一路（保留有效已阅版到本轮结束）：R1 继续按 sem-1 计票，补译
  留待下一轮——本实现的范围闸门同样支持该做法（sem-1 轮次不被新译文污染）。
- **本仓实现并排演第二路**：`classify_revisions` 判定补译为
  `substantive` → R1 立即封存（`for=1`，BN-0001 旧回执与选票存档可查、
  签名仍有效）；开 R2/sem-2，三终端用 `replace_branch` 单换补译分支
  （旧机仍走 schema v1），全体重新陪同读案并取得 R2 回执；BN-0001 用新
  回执投 R2，两台旧机完成首次正式陪读确认后投票。R2 结果
  `for=2 / against=1`（BN-0001、BN-0002 赞成，BN-0003 反对），
  哈希链校验通过；R1 封存计数保持 1，BN-0001 在两轮各一票分属不同轮次，
  **不存在重复计入**；旧 sem-1 回执尝试投 R2 被范围闸门拒绝。

### 6. 三个保留行走（`meeting_rehearsal.py` 第 11–13 节，亦有单测）

1. **同一票号 BN-0001 首次获准发言**：未签到无票 → 开会+签到出票 →
   陪读回执 → 首票入链计入。
2. **仅换展示语义**：同一 sem-1 下 ar-AE 双数句切换为 ar-EG 方言句
   （或 tr-1→tr-2 润色），框架哈希与 `semantic_rev` 不变、分类
   `display_only/same_round`，同轮回执与投票继续有效。
3. **仅改委托有效期**：同一委托场景把 `valid_until` 从 11:00 改为
   投票整点 10:30（左闭右开边界失效）：宽窗口受托票计入委托席
   BN-0101（`for=1`），窄窗口被拒且计票为 0。

> 教学实现说明：`signing.py`/`agenda.py` 的 HMAC 与哈希链、`seal.py`
> 的密封原语均用于演示工程结构，生产环境应替换为平台密钥库/TEE 与
> 成熟签名、AEAD（Ed25519/AES-GCM）。

## 排演覆盖的题目要点

- 数字 2 的地区分叉：`ar-AE → two`（双数），`ru-RU → few`；
- 地区切换（ar-AE/ar-EG 方言）、语法性别、敬语分支、数量代入；
- 两台旧机都缺 ✨ 字形：`gala.ribbon` 靠仍公开的后备词 `gala.opening_note` 播完；
- 字幕员给定行宽（26）、断句规则与两条连播单，输出含 RTL 隔离的完整字幕；
- 揭幕时刻原子替换后备来源 → 还原目录 → 单换旧机支持的 v1 分支；
- 第三台离线机留存已发布包，以相同订单复演，来源序列与安全表达完全一致。

> 教学实现说明：`seal.py` 的加密原语用于演示密封/防篡改的工程结构，
> 生产环境应替换为平台 Keystore/TEE 与成熟 AEAD（如 AES-GCM）。
