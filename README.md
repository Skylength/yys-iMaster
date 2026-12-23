# yys-iMaster

一款计划开源的《阴阳师》斗技助手。你选择想学的主播和体系，导入本地录像。斗技时，助手在两个时刻提供建议。

| 时刻 | 你能看到什么 |
| --- | --- |
| 翻牌时 | 在相似的禁选和已亮阵容下，主播下一手常翻谁、对方常出什么、各有多少场记录 |
| 开战前 | 双方阵容确定后，给出一张简短的打法卡，说明开局目标、先后手分支和主要风险 |

**当前进度**　Windows 版支持批量解析、逐局核对、历史统计和实时小窗。V2 预览可比较第三手变阵，按阵容查找技能依据，五手亮齐后展示本地打法卡。真实客户端的缩放、遮挡与延迟仍需实测。

[产品需求](docs/PRD.md) · [V1.0 Windows 技术设计](docs/TECHNICAL_DESIGN.md) · [共享经验库](samples/experience.sqlite3) · [93 场翻牌样本](samples/matches.json)

## 禅吞斗技攻略

[阅读全文](docs/禅吞斗技攻略.md) · [翻牌策略 JSON](docs/strategy.json)

攻略和策略笔记依据 8 份录像、268 场对局整理。攻略分开讲有禁选与无禁选的翻牌路线，涵盖配速、鬼火分配、开局选人和失手后的补救，末尾有四道临场练习。

## 用 Codex 续写翻牌经验

[翻牌经验笔记](docs/strategy.json) 分为有禁选（BAN）和无禁选（NO_BAN）。按双方已亮阵容查下一手。有禁选时，先匹配我方禁选，再匹配对方禁选列表中的任意一项。笔记只列候选和简短打法，客户端的录像统计和导图仍独立计算。

新增录像后，让 Codex 按模式核对并更新受影响的分支。局号、转写和推断依据留在本地库，笔记只保留影响选牌的条件。

## 直接体验已有复盘

[共享经验库](samples/experience.sqlite3) 收录 8 份录像的 268 场对局，其中 258 场完整翻牌。前 5 份录像保留了 155 份 AI 复盘、154 份开局提示和三次变阵对比。新增的 103 场已纳入翻牌统计和攻略，未逐局生成 AI 复盘。全部 8 份录像的第三手分布可离线查询，跨局 AI 分析只缓存了前 3、4、5 份录像的结果。

在 Windows 上使用源码时，先安装 Python 3.13 和 uv，在仓库根目录用 PowerShell 启动。下面的命令首次运行时创建一份独立的工作库，以后沿用这份副本。

```powershell
if (-not (Test-Path -LiteralPath .\experience.sqlite3)) {
    Copy-Item -LiteralPath .\samples\experience.sqlite3 -Destination .\experience.sqlite3
}
uv run --frozen imaster --db .\experience.sqlite3
```

使用 Windows 客户端时，将共享库复制到自己的目录，在「设置」中选中副本并重启。双击「开局」列可查看单局复盘，点击「变阵对比」可查看第三手的选择分布。前 93 场与原有 JSON 样本相同，无需重复导入。

共享库按 A 至 H 标记录像，保留局号、时间点、双方翻牌、胜负、已有模型结论和机制出处。原片路径、用户标签、识别图像、转写原文、技能全文和用量账单均已移除。F、A、S 编号仅供定位。旧工作库不会自动更新。要查看新版，请另存一份副本并在「设置」中切换，避免覆盖个人数据。

## 快速开始

1. 在 Windows x64 解压完整目录，运行 `yys-iMaster.exe`。使用源码时按下节启动。
2. 拖入 MP4 或选择文件夹。导入在本机后台进行，按内容去重。完成后可为单份录像补充玩家、体系、版本和日期。
3. 勾选「仅待核」，双击一局查看名牌和头像，按需修正。更新词表后点「补读缺牌」，复用已有证据，已手动修正的位置不变。
4. 选择参考范围，再选择游戏窗口，点「开始识别」。助手按双方已经亮出的牌给出我方参考、对手预测和样本数，五手亮齐即停止推荐。关闭小窗结束识别。

首版针对简体中文、16∶9、游戏内容占满画面的录像，按 1280 × 720 定位。直播套框、遮挡或界面改版可能造成漏识别。未读到胜负时保留为空，不进入胜率分母。用户数据默认在 `%LOCALAPPDATA%\yys-iMaster\history.sqlite3`，可在「设置」中切换现有数据库，重启生效。

## 从录像学习开局打法

1. 导入后点击「学习打法」，选择单局或当前列表。只处理已完成导入且双方阵容齐全的记录。首次使用需下载约 164 MB 的 [SenseVoice 与语音检测模型](https://k2-fsa.github.io/sherpa/onnx/sense-voice/pretrained.html)，缓存在 `%LOCALAPPDATA%\yys-iMaster\models`。FFmpeg 在本机解码音轨，按局转写，视觉模块从开战后最多 30 秒提取行动条头像和最多 8 张关键帧。
2. 需要模型提炼时，勾选调用 `gpt-6.3-astra`，在密码框输入本次密钥，或通过进程环境变量 `IMASTER_API_KEY` 提供。会向 `https://api.siyan.cc.cd/v1/chat/completions` 发送阵容、禁选、部分自动转写、头像观测记录和局部画面，可能收费。裁剪和文本过滤无法保证遮住所有直播叠层。仅使用有权处理的录像。应用不保存输入的密钥。
3. 双击「开局」列查看复盘。F 对应视频帧，A 对应行动条头像，S 对应转写。转写可能混入歌词或听错名字，头像变化不等于实际出手。模型的画面解读和应对建议可按编号核对。
4. 五手亮齐后，小窗在所选参考范围内匹配相同禁选和双方相同的五人阵容，优先选手序一致的案例。卡片显示约 12 秒，依据不足时提示暂无经验。实战不发起模型请求。

新复盘会按本局式神选取技能、升级效果与印记信息，并附上通用机制。首次分析时会下载约 2 MB 的[社区资料](src/imaster/resources/NOTICE.md)，存入 `%LOCALAPPDATA%\yys-iMaster\knowledge`。开局目标需同时引用画面或行动条和本局技能。K 为技能，G 为一般机制，Y 为转写中提到的御魂。资料只说明可能的效果，无法确认玩家的技能等级、实际速度或佩戴的御魂。

每局的转写、开局画面、模型结果分别缓存在当前 SQLite 库。默认跳过已完成的阶段。勾选「更新尚未使用当前机制库的旧卡」会重新分析过期记录并产生费用，当前版本仍跳过。新结果写入前保留旧卡。修正阵容、禁选或模式会使旧卡失效，只改胜负会保留卡片。已提取的内容可离线查看，完整战斗动画、原始声音和未采样的细节仍需原片。请勿公开分享个人工作库。

## 查看下一份录像的用量

在「参考范围」选中新录像，运行「学习打法」后点「AI 用量」。默认显示该录像的累计请求，可以切换到最近一次发出请求的批次。录入三个每百万 Token 的单价与币种后，按当前单价重算预估费用。若网关对缓存与非缓存输入同价，两项输入填写相同数字。未设置时只显示用量。

- 默认将同一录像、同一模式、我方前两手一致且共用至少四个不同式神的对局两两配对。共用技能资料，画面、转写、引用和结果按局隔离。网关不支持多图时，取消合并或使用 `--single`。两局只计一次请求，部分成功时再次学习会跳过成功局。
- 固定提示和通用机制放在请求前部。缓存输入以网关报告为准，缓存输入和图片包含在输入内，推理包含在输出内。预估金额按普通输入、缓存输入和输出分别计价。没有单独报告图片等细项时显示「—」。用量缺报的请求单列为未知，不能据此判断免费。
- 本地命中不产生模型用量。单份录像的变阵对比归到该录像，多录像对比单列。用量表只记录归属、批次、请求状态和计数，不保存密钥或请求正文。旧版完成的分析没有历史用量，不会补记为零。

## 第四、五手与导图

双方亮齐三手或四手后，小窗按双方各自已亮的式神组合统计，忽略次序，保留重复数量。先查相同模式、相同双方禁选的录像。没有匹配时，有禁选局可单独列出不同禁选下的历史选择，过滤当前被禁的式神。不同模式不合并。前两手仍优先匹配原顺序。

小窗另列「禅吞 Qzz」导图中已整理的部分路线。导图不增加录像样本，也不计入胜率。速度未知时会同时列出快慢分支。导图明确指定对方第三手或第四手时，只有对应位置满足条件才显示。规则在 [guide.json](src/imaster/resources/guide.json)，未确认的简称和搭配暂不录入。命令行查询加 `--guide` 可分开查看两类提示。

## 第三手变阵对比

点击「变阵对比」，选择我方前两手。面板比较当前参考范围内最常出现的两个第三手候选，同时显示其他选择和对应局号。分组区分版本、有无禁选和对方前两手组合，组内按具体双方禁选、来源录像展开。对方第三手及后续选人、结局均不参与分组。版本未知的记录单独归组。

选择「提炼机制假设」会将候选、技能和按匿名录像编号汇总的禁选与选择次数发送给模型。仅比较两个候选都能选的记录。模型解释可能的取舍和失效条件，统计次数由本地计算。同一数据和机制版本优先使用缓存。实战小窗仅在双方禁选吻合时补充对比，发现不同录像的主要选择相反时显示来源分歧。该功能无法证明选用率高的候选一定更强。

## 开发与验证

使用 Windows x64、Python 3.13 和 uv。将 FFmpeg、ffprobe 放在 PATH 或通过 `IMASTER_FFMPEG_DIR` 指定所在目录。目录包内附解码工具和 OCR 模型，无需安装 Python。

```powershell
uv sync --frozen
uv run --frozen imaster
uv run --frozen pytest -q
uv run --frozen ruff check src tests scripts
.\scripts\build.ps1
```

下面的命令使用独立数据库。查询默认无禁选。用 `--ban 我方禁选 对方禁选` 指定双方禁选，`--ours` 和 `--theirs` 依次列出已经公开的手次。两边均留空表示查询第一手。

```powershell
uv run --frozen imaster --db sample.sqlite3 import '.\videos'
uv run --frozen imaster --db sample.sqlite3 recheck
uv run --frozen imaster --db sample.sqlite3 query --ours 禅心云外镜 --theirs 笼梦祸津神
uv run --frozen imaster --db sample.sqlite3 query --ban 神酿星熊童子 神无月
uv run --frozen imaster --db sample.sqlite3 export matches.json
uv run --frozen imaster --db sample.sqlite3
```

已导入的对局可通过命令行学习。省略 `--ids` 会处理库内全部符合条件的对局。仅加上 `--ai` 时才使用外部模型。

```powershell
uv run --frozen imaster --db sample.sqlite3 learn --ids 1 2 3
uv run --frozen imaster --db sample.sqlite3 learn --ids 1 2 3 --ai
uv run --frozen imaster --db sample.sqlite3 learn --ids 3 --ai --upgrade
uv run --frozen imaster --db sample.sqlite3 review 3
uv run --frozen imaster --db sample.sqlite3 compare --ours 禅心云外镜 鬼王酒吞童子 --choices 百羽凤凰火 鬼金羊
uv run --frozen imaster --db sample.sqlite3 usage
uv run --frozen imaster --db sample.sqlite3 usage --recording 5 --last --json
```

`usage --recording 0` 单列多录像对比。`usage --rates INPUT CACHED OUTPUT --currency CNY` 中三项依次为每百万普通输入、缓存输入和输出的数字单价，币种可修改。`--clear-rates` 只清除单价。金额仅供估算，实际收费以网关账单为准。

`compare` 默认只读统计与已有分析，追加 `--ai` 才会对未缓存的分组发起请求。可使用 `--player`、`--team` 和 `--patch` 限定范围。

中断后重新导入同一内容会从头解码，跳过已保存局次。手动编辑只影响该局。导出的 JSON 包含原路径和来源信息，分享前请检查。名录来源及许可见[资源说明](src/imaster/resources/NOTICE.md)。

### 用样本验证推荐

[`samples/matches.json`](samples/matches.json) 是三份录像的核对结果，共 93 场，含 6 场亮牌前结束的对局。它可以直接传给统计函数，无需原片或数据库。在仓库根目录运行以下命令可查询无禁选第二手。

```powershell
@'
import json
from pathlib import Path
from imaster.stats import recommend

rows = json.loads(Path("samples/matches.json").read_text(encoding="utf-8"))
print(recommend(rows, "NO_BAN", None, ["禅心云外镜"], ["笼梦祸津神"]))
'@ | uv run --frozen python -X utf8 -
```

`recording_id` 为匿名录像编号，`seq` 为片内局次。`bans` 按我方、对手排列，`ours` 和 `theirs` 按第一至第五手排列。5 场胜负未知，`result` 保留为 `null`。`manual = 1` 标记了 7 场补记胜负和 1 场推定补牌（第 40 号记录，对手首手推定为思金神）。后续新增对局保存在数据库中。

## 交付顺序

- **V1 · 翻牌助手**　先打通录像导入、本地统计和实时提示。无需账号注册、御魂面板录入或大模型服务。
- **V2 · 开局教练**　从高手解说、实战事件与游戏机制提炼打法。学习阶段可使用用户配置的模型服务，实战优先读取本地经验。

助手只观察用户选定的画面，不读取游戏内存，不代替玩家选人或操作。项目由玩家独立发起，与游戏官方无关联。
