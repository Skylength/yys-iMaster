# yys-iMaster

一款计划开源的《阴阳师》斗技助手。你选择想学的主播和体系，导入本地录像。斗技时，助手在两个时刻提供建议。

| 时刻 | 你能看到什么 |
| --- | --- |
| 翻牌时 | 在相似的禁选和已亮阵容下，主播下一手常翻谁、对方常出什么、各有多少场记录 |
| 开战前 | 双方阵容确定后，给出一张简短的打法卡，说明开局目标、先后手分支和主要风险 |

**当前进度**　Windows V1.0 Alpha 已支持批量解析、逐局核对、历史统计和实时小窗。开局打法卡属于 V2。实时采集已在本机测试窗口跑通，仍需网易桌面客户端实测。

[产品需求](docs/PRD.md) · [V1.0 Windows 技术设计](docs/TECHNICAL_DESIGN.md) · [93 场翻牌样本](samples/matches.json)

## 快速开始

1. 在 Windows x64 解压完整目录，运行 `yys-iMaster.exe`。使用源码时按下节启动。
2. 拖入 MP4 或选择文件夹。导入在本机后台进行，按内容去重。完成后可为单份录像补充玩家、体系、版本和日期。
3. 勾选「仅待核」，双击一局查看名牌和头像，按需修正。更新词表后点「补读缺牌」，复用已有证据，已手动修正的位置不变。
4. 选择参考范围，再选择游戏窗口，点「开始识别」。助手按双方已经亮出的牌给出我方参考、对手预测和样本数，五手亮齐即停止推荐。关闭小窗结束识别。

首版针对简体中文、16∶9、游戏内容占满画面的录像，按 1280 × 720 定位。直播套框、遮挡或界面改版可能造成漏识别。未读到胜负时保留为空，不进入胜率分母。用户数据默认在 `%LOCALAPPDATA%\yys-iMaster\history.sqlite3`，可在「设置」中切换现有数据库，重启生效。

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
