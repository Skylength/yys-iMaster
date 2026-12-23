"""Windows 学习中心和实时置顶助手。"""

import os
import sys
from html import escape
from pathlib import Path
from threading import Event

from PySide6.QtCore import QSettings, Qt, QThread, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import coach, compare, guide, history, importer, learn, live, review, stats, usage
from .vision import ROSTER

STYLE = """
QWidget {background:#F4F6FA;color:#253954;font:10pt 'Microsoft YaHei UI';}
QLabel{background:transparent}
QLabel#title{font-size:18pt;font-weight:700;color:#16324B}
QLabel#note{color:#586F84;font-size:9pt}
QLabel#brand{font-size:15pt;font-weight:700;color:#08796D}
QPushButton,QComboBox,QLineEdit{padding:6px 10px;border:1px solid #D2DCE5;border-radius:6px;background:white}
QPushButton:hover{border-color:#178579;background:#EEFBF9}
QPushButton#primary{background:#07786F;color:white;border-color:#07786F;font-weight:600}
QPushButton#primary:hover{background:#086460}
QPushButton:disabled{color:#9CA9B4;background:#E2E7EC;border-color:#E2E7EC}
QTableWidget{background:white;gridline-color:#E8EDF2;alternate-background-color:#F9FBFD;selection-background-color:#D6F2EB;selection-color:#173946;border:1px solid #DCE4EC;border-radius:6px}
QTableWidget::item{padding:5px}
QHeaderView::section{font-weight:bold;background:#E8EEF4;color:#4B647D;border:0;padding:9px}
QProgressBar{border:none;background:#DDE6ED;border-radius:3px;height:6px}
QProgressBar::chunk{background:#17A797;border-radius:3px}
QMenu{background:white;border:1px solid #d2dce5;padding:6px}
QMenu::item{padding:6px 12px}
QMenu::item:selected{background:#D6F2EB}
"""


def label(s, style=""):
    l = QLabel(s)
    l.setObjectName(style)
    l.setTextFormat(Qt.TextFormat.PlainText)
    l.setWordWrap(True)
    return l


def button(text, action, primary=False):
    b = QPushButton(text)
    if primary:
        b.setObjectName("primary")
    b.clicked.connect(action)
    return b


def line(*widgets):
    box = QHBoxLayout()
    for w in widgets:
        if w is None:
            box.addStretch()
        elif isinstance(w, str):
            box.addWidget(label(w))
        else:
            box.addWidget(w)
    return box


def clock(ms):
    s = int(ms // 1000)
    return f"{s // 3600:02}:{s // 60 % 60:02}:{s % 60:02}"


def combo(choices, chosen=None):
    box = QComboBox()
    for title, value in choices:
        box.addItem(title, value)
    box.setCurrentIndex(max(0, box.findData(chosen)))
    return box


def pick(name):
    box = QComboBox()
    box.setEditable(True)
    box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    box.addItems(["", *sorted(ROSTER)])
    box.setCurrentText(name or "")
    box.completer().setFilterMode(Qt.MatchFlag.MatchContains)
    box.setMinimumWidth(158)
    return box


def actions(dialog):
    b = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
    )
    b.button(QDialogButtonBox.StandardButton.Save).setText("保存")
    b.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
    b.accepted.connect(dialog.accept)
    b.rejected.connect(dialog.reject)
    return b


class Correction(QDialog):
    def __init__(self, parent, data, evidence=None):
        super().__init__(parent)
        self.setWindowTitle("核对阵容")
        self.depth = data.get("shown", 5)
        self.value = None
        v = QVBoxLayout(self)
        self.mode = combo(
            [("待确认", "UNKNOWN"), ("无禁选", "NO_BAN"), ("有禁选", "BAN")], data["mode"]
        )
        self.result = combo(
            [("胜负未知", None), ("胜利", "win"), ("失败", "loss")], data.get("result")
        )
        v.addLayout(
            line("模式", self.mode, None, *(["结算", self.result] if evidence is not None else []))
        )
        grid = QGridLayout()
        v.addLayout(grid)
        self.pairs = []
        for side, k in enumerate(["主播 / 我方", "对手"]):
            grid.addWidget(label(k), 0, 1 + side * 2)
        for i in range(self.depth + 1):
            grid.addWidget(label("禁选" if i == 0 else f"第 {i} 手"), i + 1, 0)
            pair = []
            for side, key in enumerate(["ours", "theirs"]):
                name = data[key][i - 1] if i else data["bans"][side]
                box = pick(name)
                pair.append(box)
                grid.addWidget(box, i + 1, 1 + side * 2)
                if evidence is not None:
                    hint = label("", "note")
                    obs = evidence.get((i, side))
                    if obs:
                        pm = QPixmap()
                        pm.loadFromData(obs["crop"])
                        hint.setPixmap(
                            pm.scaledToHeight(
                                70 if "raw" in obs else 44,
                                Qt.TransformationMode.SmoothTransformation,
                            )
                        )
                        hint.setToolTip(
                            f"{clock(obs['ms'])}  OCR  {obs['raw']}  {obs['score']:.2f}"
                            if "raw" in obs
                            else "未读取到名牌，显示该位置的头像"
                        )
                    grid.addWidget(hint, i + 1, 2 + side * 2)
            self.pairs.append(pair)
        self.mode.currentIndexChanged.connect(self.set_ban)
        self.set_ban()
        v.addWidget(label("输入正式名或从列表选择。留空表示未知，修正仅对本局生效。", "note"))
        v.addWidget(actions(self))

    def set_ban(self):
        for box in self.pairs[0]:
            box.setEnabled(self.mode.currentData() == "BAN")

    def accept(self):
        values = [[b.currentText().strip() or None for b in pair] for pair in self.pairs]
        mode = self.mode.currentData()
        if mode != "BAN":
            values[0] = [None, None]
        if any(n and n not in ROSTER for p in values for n in p):
            QMessageBox.warning(self, "核对阵容", "请选择名录中已有的正式名。")
            return
        if set(filter(None, values[0])).intersection(n for p in values[1:] for n in p):
            QMessageBox.warning(self, "核对阵容", "上阵式神和禁选冲突，请检查。")
            return
        self.value = {
            "mode": mode,
            "bans": values[0],
            "ours": [p[0] for p in values[1:]],
            "theirs": [p[1] for p in values[1:]],
            "result": self.result.currentData(),
        }
        super().accept()


class Batch(QThread):
    message = Signal(str, int)
    updated = Signal()

    def __init__(self, path, files, player):
        super().__init__()
        self.files, self.path, self.player = files, path, player
        self.gate = Event()
        self.gate.set()
        self.errors = []

    def checkpoint(self):
        self.gate.wait()
        return not self.isInterruptionRequested()

    def run(self):
        try:
            paths = importer.videos(self.files)
            added = duplicates = 0
            with history.library(self.path) as db:
                for j, file in enumerate(paths, 1):
                    if not self.checkpoint():
                        return

                    def send(ms, dur, n, j=j, file=file):
                        self.message.emit(
                            f"{j}/{len(paths)}   {file.name}    {clock(ms)} / {clock(dur)}    已分析 {n} 场",
                            min(100, int(100 * ((j - 1) + ms / dur) / len(paths))),
                        )

                    self.message.emit(f"检查 {file.name} …", int(100 * (j - 1) / len(paths)))
                    try:
                        _, status = importer.import_video(
                            db,
                            file,
                            metadata={"player": self.player},
                            on_progress=send,
                            checkpoint=self.checkpoint,
                        )
                        added += status == "done"
                        duplicates += status == "duplicate"
                    except Exception as e:  # noqa: BLE001 单份错误不打断队列
                        self.errors.append(f"{file.name} · {e}")
                    self.updated.emit()
                added_slots = history.recheck(db)
            self.message.emit(
                f"已导入 {added} 份录像，跳过 {duplicates} 份重复，失败 {len(self.errors)} 份。重新核对历史记录后补齐 {added_slots} 个位置。",
                100,
            )
        except Exception as ex:  # noqa: BLE001 给主窗口汇总错误
            self.errors.append(str(ex))


class Learning(Batch):
    def __init__(self, path, ids, key, upgrade=False, paired=True):
        super().__init__(path, [], "")
        self.ids = ids
        self.key = key
        self.upgrade = upgrade
        self.paired = paired
        self.run_id = usage.new_run()

    def run(self):
        def report(text):
            self.message.emit(text, -1)

        try:
            with history.library(self.path) as db:
                rows = learn.sessions(db, ids=self.ids)
                learn.extract(db, rows, progress=report, cancelled=lambda: not self.checkpoint())
                if self.key and self.checkpoint():
                    learn.distill(
                        db,
                        rows,
                        self.key,
                        upgrade=self.upgrade,
                        paired=self.paired,
                        run=self.run_id,
                        progress=report,
                        cancelled=lambda: not self.checkpoint(),
                    )
                if self.checkpoint():
                    saved = history.lessons(db)
                    count = sum(bool(saved.get(r["id"], {}).get("goal")) for r in rows)
                    report(
                        f"已处理 {len(rows)} 场，可用开局卡 {count} 张。"
                        + usage.brief(db, coach.MODEL, self.run_id)
                    )
        except Exception as e:  # noqa: BLE001 在主窗口呈现后台任务错误
            self.errors.append(str(e))
            report("学习中断 · 已保存完成的阶段")
        finally:
            self.key = None


class Comparison(Batch):
    def __init__(self, path, report, key):
        super().__init__(path, [], "")
        self.report = report
        self.key = key
        self.run_id = usage.new_run()

    def run(self):
        try:
            self.message.emit("正在汇总第三手的选择与例外条件…", -1)
            with history.library(self.path) as db:
                data = compare.explain(db, self.report, self.key, run=self.run_id)
                bill = usage.brief(db, coach.MODEL, self.run_id)
            self.message.emit(f"已提炼 {len(data['findings'])} 组机制假设。" + bill, 100)
        except Exception as exc:  # noqa: BLE001 后台任务错误交付主窗口
            self.errors.append(str(exc))
            self.message.emit("对比未完成，本地统计仍可用。", 100)
        finally:
            self.key = None


class Overlay(QWidget):
    closed = Signal()

    def closeEvent(self, e):
        self.closed.emit()
        e.accept()

    def __init__(self):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle("yys-iMaster   /   翻牌助手")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMinimumWidth(390)
        self.resize(420, 480)
        self.setStyleSheet("""
            QWidget{background:#11273b;color:#f4f8fc;font-size:10pt}
            QLabel#brand{color:#7bdfcb;font-weight:bold;font-size:13pt}
            QLabel#note{color:#a9c0d4;font-size:9pt}
            QPushButton{background:#203e57;border:1px solid #42627c;color:white;padding:4px 10px}
            QPushButton:hover{background:#33516d}
        """)
        self.rows = []
        self.lessons = {}
        self.comparisons = {}
        self.current = None
        self.manual = {}
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 18)
        v.setSpacing(12)
        self.stage = label("等待识别", "brand")
        self.fix = button("修正", self.correct)
        v.addLayout(line(self.stage, None, self.fix))
        self.scope = label("", "note")
        v.addWidget(self.scope)
        self.lineup = label("")
        v.addWidget(self.lineup)
        self.body = label("")
        self.body.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.body)
        v.addStretch()
        self.footer = label("", "note")
        v.addWidget(self.footer)

    def reset(self):
        self.current = None
        self.manual.clear()
        self.display("正在连接…", None)

    def correct(self):
        data = self.merged()
        dlg = Correction(self, data)
        if dlg.exec() and self.current and data["token"] == self.current["token"]:
            new = dlg.value
            for key in ("ours", "theirs"):
                for i, v in enumerate(new[key]):
                    if v != data[key][i]:
                        self.manual[(key, i)] = v
            if new["mode"] != data["mode"] or new["bans"] != data["bans"]:
                self.manual["mode"] = new["mode"]
                self.manual["bans"] = new["bans"]
            self.display("已修正", self.current)

    def merged(self):
        d = self.current.copy()
        for key in ("ours", "theirs"):
            d[key] = [self.manual.get((key, i), d[key][i]) for i in range(d["shown"])]
        for key in ("mode", "bans"):
            d[key] = self.manual.get(key, d[key])
        return d

    def display(self, status, data):
        self.footer.setText("频率来自选定录像。仅有一例时只展示当时的翻牌。")
        self.fix.setEnabled(data is not None)
        self.stage.setText(status)
        self.body.clear()
        self.lineup.clear()
        self.current = data
        if not data:
            return
        if self.manual.get("token") != data["token"]:
            self.manual = {"token": data["token"]}
        d = self.merged()
        n = d["shown"]
        ban = {
            "BAN": "禁选　" + " / ".join(x or "？" for x in d["bans"]),
            "NO_BAN": "无禁选",
            "UNKNOWN": "禁选待确认",
        }[d["mode"]]
        self.lineup.setText(
            ban
            + "\n"
            + "\n".join(
                s + "　" + "  ".join(x or "？" for x in d[k])
                for s, k in [("我方", "ours"), ("对手", "theirs")]
            )
        )
        if n == 5:
            self.footer.setText("仅匹配相同禁选和双方阵容。可在开局复盘中核对依据。")
            self.stage.setText("双方已亮齐")
            hit = coach.lookup(self.rows, self.lessons, d)
            if not hit:
                self.body.setText("暂无同阵容开局经验")
                return
            exact, mid, lesson = hit
            self.stage.setText("开局提示 · 模型推断")
            lines = [f"参考 #{mid} · " + ("同阵容同顺序" if exact else "同阵容，翻牌顺序不同")]
            for key in ("goal", "first", "second", "risk"):
                if lesson[key]:
                    lines.append(
                        f'<font color="#72decf">{coach.FIELDS[key]}</font>　'
                        + escape(lesson[key]["text"])
                    )
            self.body.setText("<br><br>".join(lines))
            return
        if (
            d["mode"] == "UNKNOWN"
            or (d["mode"] == "BAN" and not all(d["bans"]))
            or not all(d["ours"] + d["theirs"])
        ):
            self.stage.setText("等待确认 · 可手动修正")
            return
        self.stage.setText(f"准备第 {n + 1} 手")
        groups = stats.recommend(self.rows, d["mode"], d["bans"], d["ours"], d["theirs"])
        tips = guide.hints(d["mode"], d["bans"], d["ours"], d["theirs"])
        if not groups and not tips:
            self.body.setText("暂无相似对局" if self.rows else "请先导入录像或调整参考范围")
            return
        parts = []
        if tips:
            parts.append(f'<font color="#ffcb91">禅吞 Qzz 导图节选 · 第 {n + 1} 手</font>')
            parts.extend(escape(tip) for tip in tips)
            if not groups:
                parts.append("当前范围无匹配录像")
        titles = {
            "exact": "顺序相同",
            "unordered": "仅顺序不同",
            "lineup": "双方组合相同 · 不限顺序",
            "other_bans": "不同禁选 · 仅看历史选牌",
        }
        for g in groups:
            parts.append("<b>" + titles[g["kind"]] + "</b>")
            for key, title, color in [
                ("ours", "我方参考", "#72decf"),
                ("theirs", "对手预测", "#ffbb8f"),
            ]:
                parts.append(f'<font color="{color}">{title}</font>')
                choices = g[key]
                if not choices:
                    parts.append("暂无记录")
                for c in choices[:3]:
                    if c["total"] == 1:
                        parts.append(f"{c['name']}　仅 1 例 · #{c['ids'][0]}")
                        continue
                    s = f"{c['name']}　{c['count']}/{c['total']} ({c['count'] / c['total']:.0%})"
                    if key == "ours" and c["known"] and g["kind"] != "other_bans":
                        s += f"　胜 {c['wins']}/{c['known']}"
                    parts.append(s)
            parts.append("")
        if n == 2:
            report, notes = self.comparisons.get(tuple(d["ours"]), (None, None))
            tip = compare.hint(report, notes, d)
            if tip:
                parts.append(
                    '<font color="#ffcb91">' + escape(tip).replace("\n", "<br>") + "</font>"
                )
        self.body.setText("<br>".join(parts))


class MainWindow(QMainWindow):
    def __init__(self, path):
        super().__init__()
        self.setWindowTitle("yys-iMaster   /   斗技学习中心")
        self.resize(1130, 735)
        self.path = path
        self.watch = self.batch = None
        self.overlay = Overlay()
        self.overlay.closed.connect(self.stop_watch)
        self.overlay.setParent(self, self.overlay.windowFlags())
        self.setAcceptDrops(True)
        root = QWidget()
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(26, 22, 26, 20)
        v.setSpacing(14)
        self.launch = button("开始识别", self.toggle, True)
        self.selector = QComboBox()
        self.selector.setMinimumWidth(225)
        self.selector.setMaximumWidth(315)
        self.selector.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.choose = button("刷新窗口", self.refresh_windows)
        v.addLayout(
            line(
                label("yys-iMaster", "brand"),
                None,
                self.selector,
                self.choose,
                self.launch,
                button("AI 用量", self.show_usage),
                button("设置", self.settings),
            )
        )
        v.addSpacing(6)
        self.player = QLineEdit()
        self.player.setPlaceholderText("参考玩家（可选）")
        self.player.setMaximumWidth(166)
        self.add = button("导入录像", self.select, True)
        self.folder = button("选择文件夹", self.select_folder)
        self.recheck = button("补读缺牌", self.recheck_history)
        self.study_btn = button("学习打法", self.start_learning, True)
        self.compare_btn = button("变阵对比", self.show_comparison)
        v.addLayout(line(label("学习中心", "title"), None, self.player, self.folder, self.add))
        self.note = label(
            "将 MP4 拖到窗口，或选择录像目录。导入时自动提取禁选、双方五手和胜负。", "note"
        )
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setMaximumHeight(6)
        self.progress.hide()
        v.addWidget(self.note)
        v.addWidget(self.progress)
        self.source = QComboBox()
        self.source.setMinimumWidth(185)
        self.source.setMaximumWidth(280)
        self.filters = [QComboBox() for _ in range(3)]
        for b in [self.source, *self.filters]:
            b.currentIndexChanged.connect(self.populate)
        self.only = QCheckBox("仅待核")
        self.only.toggled.connect(self.populate)
        v.addLayout(
            line(
                "参考范围",
                self.source,
                *self.filters,
                button("编辑来源", self.edit_source),
                None,
                self.only,
            )
        )
        self.summary = label("")
        v.addWidget(self.summary)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["局次 / 起点", "禁选 · 我 / 敌", "我方 · 一至五手", "对手 · 一至五手", "结算", "开局"]
        )
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(64)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        h = self.table.horizontalHeader()
        h.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for j in (2, 3):
            h.setSectionResizeMode(j, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 126)
        self.table.setColumnWidth(1, 145)
        self.table.setColumnWidth(4, 84)
        self.table.setColumnWidth(5, 90)
        self.table.doubleClicked.connect(
            lambda cell: self.show_review() if cell.column() == 5 else self.edit_game()
        )
        v.addWidget(self.table, 1)
        v.addLayout(
            line(
                label("双击名牌可核对，双击开局列看复盘。", "note"),
                None,
                self.recheck,
                button("核对选中局", self.edit_game),
                button("开局复盘", self.show_review),
                self.compare_btn,
                self.study_btn,
            )
        )
        self.refresh_windows()
        self.reload()

    def refresh_windows(self):
        self.selector.clear()
        self.selector.addItem("选择游戏窗口", None)
        for hwnd, title in live.windows():
            self.selector.addItem(f"{title}  [{hwnd:X}]", hwnd)

    def reload(self):
        with history.library(self.path) as db:
            self.sources = history.sources(db)
        for b, field, title in zip(
            [self.source, *self.filters],
            ["id", "player", "team", "patch"],
            ["全部已导入录像", "全部玩家", "全部体系", "全部版本"],
        ):
            prev = b.currentData()
            b.blockSignals(True)
            b.clear()
            b.addItem(title, None)
            for r in self.sources:
                val = r[field]
                if not val or b.findData(val) != -1:
                    continue
                caption = Path(r["path"]).name if field == "id" else val
                if field == "id" and r["status"] != "done":
                    caption += "（未完成）"
                b.addItem(caption, val)
            b.setCurrentIndex(max(0, b.findData(prev)))
            b.blockSignals(False)
        self.populate()

    def populate(self):
        values = [b.currentData() for b in self.filters]
        rid = self.source.currentData()
        with history.library(self.path) as db:
            rows = history.games(db, rid, player=values[0], team=values[1], patch=values[2])
            self.overlay.lessons = history.lessons(db)
            studied = {r[0] for r in db.execute("SELECT match_id FROM studies")}
            done = {r["id"] for r in self.sources if r["status"] == "done"}
            self.overlay.rows = [r for r in rows if r["recording_id"] in done]
            self.overlay.comparisons = {}
            for pair in compare.prefixes(self.overlay.rows):
                data = compare.build(self.overlay.rows, pair)
                if data:
                    self.overlay.comparisons[pair] = (data, compare.cached(db, data))
        self.overlay.scope.setText(f"当前参考范围 · {len(self.overlay.rows)} 场")
        if self.overlay.current:
            self.overlay.display("", self.overlay.current)
        missing = [
            r for r in rows if not history.early(r) and (not history.ready(r) or not r["result"])
        ]
        self.summary.setText(
            f"{len(rows)} 场对局      ·      {sum(history.ready(r) for r in rows)} 场阵容完整      ·      {sum(history.early(r) for r in rows)} 场提前结束      ·      {len(missing)} 场待核（含胜负未知）"
        )
        self.listing = missing if self.only.isChecked() else rows
        self.table.setRowCount(len(self.listing))
        for i, r in enumerate(self.listing):
            ban = {
                "NO_BAN": "无禁选",
                "BAN": "\n".join(n or "？" for n in r["bans"]),
                "UNKNOWN": "待确认",
            }[r["mode"]]

            def names(choices):
                units = [x or "？" for x in choices]
                return "   ".join(units[:3]) + "\n" + "   ".join(units[3:])

            res = {"win": "胜利", "loss": "失败", None: "未知"}[r["result"]]
            lesson = self.overlay.lessons.get(r["id"])
            badge = "已提取" if r["id"] in studied else "—"
            if lesson:
                badge = "有提示" if lesson["goal"] else "仅复盘"
            parts = [
                f"#{r['id']}  ·  {r['seq']} 局\n{clock(r['start_ms'])}",
                ban,
                "—" if history.early(r) else names(r["ours"]),
                "—" if history.early(r) else names(r["theirs"]),
                res + ("\n提前结束" if history.early(r) else "" if history.ready(r) else "\n待核"),
                badge,
            ]
            for j, x in enumerate(parts):
                cell = QTableWidgetItem(x)
                cell.setToolTip(f"{Path(r['path']).name}   {r['player'] or ''}\n{x}")
                self.table.setItem(i, j, cell)

    def recheck_history(self):
        with history.library(self.path) as db:
            count = history.recheck(db)
        self.note.setText(f"已使用当前词表和全部已导入的头像补读 {count} 个位置，保留人工修正。")
        self.populate()

    def edit_game(self):
        if isinstance(self.batch, Learning):
            self.note.setText("学习过程中请稍后再修正阵容。")
            return
        i = self.table.currentRow()
        if i < 0:
            return
        r = self.listing[i]
        with history.library(self.path) as db:
            evidence = history.evidence(db, r["id"])
        dlg = Correction(self, r, evidence)
        if dlg.exec():
            with history.library(self.path) as db:
                history.correct(db, r["id"], **dlg.value)
            self.populate()

    def show_review(self):
        i = self.table.currentRow()
        if i < 0:
            self.note.setText("请先选择一场对局。")
            return
        r = self.listing[i]
        with history.library(self.path) as db:
            saved = history.study(db, r["id"])
        if not saved:
            self.note.setText("本局暂无复盘。点击「学习打法」提取已导入的完整对局。")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(f"开局复盘  /  #{r['id']}　{clock(r['start_ms'])}")
        dlg.resize(860, 670)
        box = QVBoxLayout(dlg)
        box.addWidget(label("我方　" + " · ".join(x or "？" for x in r["ours"])))
        box.addWidget(label("对手　" + " · ".join(x or "？" for x in r["theirs"])))
        tabs = QTabWidget()
        box.addWidget(tabs)
        for title, body in [
            ("打法与出处", review.note(r, saved)),
            ("录音转写 · 可能有误", review.transcript(saved)),
        ]:
            text = QPlainTextEdit()
            text.setStyleSheet(
                "QPlainTextEdit{padding:12px;background:white;border:none;font-size:11pt}"
            )
            text.setReadOnly(True)
            text.setPlainText(body)
            tabs.addTab(text, title)
        if saved["storyboard"]:
            panel = QScrollArea()
            pix = QPixmap()
            pix.loadFromData(saved["storyboard"])
            im = QLabel()
            im.setPixmap(pix)
            panel.setWidget(im)
            tabs.addTab(panel, "关键帧 · 原图")
        box.addWidget(
            label(f"本地缓存 · {saved['model'] or '未调用模型'}　画面解读和策略仅供参考。", "note")
        )
        dlg.exec()

    def show_comparison(self):
        groups = self.overlay.comparisons
        if not groups:
            self.note.setText("当前参考范围还没有同一开局下的两种第三手选择。")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("第三手变阵 · 按参考范围分析")
        dlg.resize(860, 680)
        box = QVBoxLayout(dlg)
        choice = QComboBox()
        for pair in groups:
            choice.addItem(" → ".join(pair))
        box.addLayout(
            line(
                "我方前两手",
                choice,
                None,
                label("仅用对手前两手作比较", "note"),
            )
        )
        notes = QPlainTextEdit()
        notes.setReadOnly(True)
        notes.setStyleSheet(
            "QPlainTextEdit{padding:12px;background:white;border:none;font-size:11pt}"
        )
        box.addWidget(notes, 1)
        state = label("", "note")
        box.addWidget(state)
        key = QLineEdit()
        key.setEchoMode(QLineEdit.EchoMode.Password)
        key.setPlaceholderText("本次密钥或 IMASTER_API_KEY")
        submit = button("提炼机制假设", dlg.accept, True)
        box.addLayout(line(key, submit, button("关闭", dlg.reject)))

        def update():
            data, analysis = list(groups.values())[choice.currentIndex()]
            notes.setPlainText(compare.describe(data, analysis))
            allowed = analysis is None and bool(compare.prompt_groups(data))
            submit.setVisible(allowed)
            key.setVisible(allowed)
            if analysis is not None:
                state.setText(
                    "已缓存 · 假设不代表主播意图或因果关系。出现来源分歧时，实战只显示分歧。"
                )
            elif allowed:
                state.setText(
                    "可将分组次数、匿名录像编号、禁选和技能资料发送给 api.siyan.cc.cd 提炼假设。一次请求，可能产生费用。"
                )
            else:
                state.setText("暂无同组两场候选记录，保留本地观察。")

        choice.currentIndexChanged.connect(update)
        update()
        dlg.finished.connect(dlg.deleteLater)
        if dlg.exec():
            secret = key.text().strip() or os.getenv("IMASTER_API_KEY", "").strip()
            key.clear()
            if not secret:
                self.note.setText("跨局提炼需要提供模型密钥。")
                return
            report, _ = list(groups.values())[choice.currentIndex()]
            self.run_batch(Comparison(self.path, report, secret))

    def start_learning(self):
        ready = {r["id"] for r in self.overlay.rows if history.ready(r)}
        ids = [r["id"] for r in self.listing if r["id"] in ready]
        if not ids:
            self.note.setText("当前列表没有已导入且阵容完整的对局。")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("学习打法")
        dlg.setFixedWidth(500)
        box = QVBoxLayout(dlg)
        scope = QComboBox()
        i = self.table.currentRow()
        if i >= 0 and self.listing[i]["id"] in ids:
            mid = self.listing[i]["id"]
            scope.addItem(f"选中一场 · #{mid}", [mid])
        scope.addItem(f"当前列表 · {len(ids)} 场完整阵容", ids)
        box.addWidget(scope)
        box.addWidget(
            label(
                "首次使用会下载约 164 MB 语音模型。本机提取语音和开局画面，已保存的局次将跳过对应阶段。",
                "note",
            )
        )
        ai = QCheckBox("调用 " + coach.MODEL + " 提炼打法")
        box.addWidget(ai)
        paired = QCheckBox("同一录像的相近对局两局一组，共用机制资料")
        paired.setChecked(True)
        paired.setEnabled(False)
        ai.toggled.connect(paired.setEnabled)
        box.addWidget(paired)
        upgrade = QCheckBox("更新尚未使用当前机制库的旧卡（会再次计费）")
        upgrade.setEnabled(False)
        ai.toggled.connect(upgrade.setEnabled)
        box.addWidget(upgrade)
        box.addWidget(
            label(
                "勾选后，首次下载社区机制资料。每局向 api.siyan.cc.cd 发送阵容、相关技能、部分转写、行动条和开局裁图，可能产生费用。原始音视频不上传。",
                "note",
            )
        )
        secret = QLineEdit()
        secret.setEchoMode(QLineEdit.EchoMode.Password)
        secret.setPlaceholderText("本次 API 密钥（或环境变量 IMASTER_API_KEY）")
        secret.setEnabled(False)
        ai.toggled.connect(secret.setEnabled)
        box.addWidget(secret)
        start = button("开始学习", dlg.accept, True)
        box.addLayout(line(None, button("取消", dlg.reject), start))
        dlg.finished.connect(dlg.deleteLater)
        if not dlg.exec():
            return
        key = None
        if ai.isChecked():
            key = secret.text().strip() or os.getenv("IMASTER_API_KEY", "").strip()
            secret.clear()
            if not key:
                self.note.setText("需要提供模型密钥，或取消勾选进行本地提取。")
                return
        self.run_batch(
            Learning(self.path, scope.currentData(), key, upgrade.isChecked(), paired.isChecked())
        )

    def edit_source(self):
        rid = self.source.currentData()
        if rid is None:
            QMessageBox.information(self, "编辑来源", "请先在参考范围中选择一份录像。")
            return
        row = next(r for r in self.sources if r["id"] == rid)
        dlg = QDialog(self)
        dlg.setWindowTitle("编辑来源")
        v = QVBoxLayout(dlg)
        v.addWidget(label(Path(row["path"]).name))
        fields = []
        for name, k in [
            ("参考玩家", "player"),
            ("斗技体系", "team"),
            ("游戏版本", "patch"),
            ("对局日期", "played"),
        ]:
            edit = QLineEdit(row[k] or "")
            fields.append(edit)
            v.addLayout(line(name, edit))
        v.addWidget(actions(dlg))
        if dlg.exec():
            with history.library(self.path) as db:
                history.tag(db, rid, *(edit.text().strip() for edit in fields))
            self.reload()

    def show_usage(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("AI 用量 · " + coach.MODEL)
        dlg.resize(830, 680)
        box = QVBoxLayout(dlg)
        source = QComboBox()
        source.addItem("全部录像与变阵对比", None)
        for r in self.sources:
            source.addItem(f"#{r['id']}　{Path(r['path']).name}", r["id"])
        source.addItem("多份录像的变阵对比", 0)
        source.setCurrentIndex(max(0, source.findData(self.source.currentData())))
        recent = QCheckBox("仅最近一次有请求的批次")
        box.addLayout(line(label("AI 用量", "title"), None, source, recent))
        totals = label("", "brand")
        box.addWidget(totals)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setStyleSheet("QPlainTextEdit{padding:10px;background:white;border:none}")
        box.addWidget(details, 1)
        with history.library(self.path) as db:
            rate = usage.rates(db, coach.MODEL)
        box.addWidget(label("参考单价 · 每百万 Token（可选）"))
        form = QGridLayout()
        fields = []
        for col, (title, field) in enumerate(
            [
                ("币种", "currency"),
                ("普通输入", "input_rate"),
                ("缓存输入", "cached_rate"),
                ("输出", "output_rate"),
            ]
        ):
            entry = QLineEdit(str(rate[field]) if rate else ("CNY" if not col else ""))
            fields.append(entry)
            form.addWidget(label(title, "note"), 0, col)
            form.addWidget(entry, 1, col)
        box.addLayout(form)
        box.addWidget(
            label(
                "按当前单价重算所选历史请求。若输入不分档，两项输入填相同单价。跨录像对比单独统计。",
                "note",
            )
        )

        def refresh():
            with history.library(self.path) as db:
                items = usage.calls(db, recording=source.currentData(), last=recent.isChecked())
                pricing = usage.rates(db, coach.MODEL)
            lines = usage.describe(items, pricing).splitlines()
            totals.setText(lines[0] if items else "暂无用量记录")
            details.setPlainText("\n".join(lines[1:] if items else lines))

        def update_rates(clear):
            try:
                prices = None if clear else [float(e.text()) for e in fields[1:]]
                with history.library(self.path) as db:
                    usage.set_rates(db, coach.MODEL, fields[0].text(), prices)
            except ValueError:
                QMessageBox.warning(dlg, "单价", "请填入币种和三个非负数字。")
                return
            if clear:
                for field in fields[1:]:
                    field.clear()
            refresh()

        source.currentIndexChanged.connect(refresh)
        recent.toggled.connect(refresh)
        box.addLayout(
            line(
                button("刷新", refresh),
                None,
                button("清除单价", lambda: update_rates(True)),
                button("保存单价", lambda: update_rates(False), True),
                button("关闭", dlg.accept),
            )
        )
        refresh()
        dlg.finished.connect(dlg.deleteLater)
        dlg.exec()

    def settings(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("本地设置")
        dlg.setMinimumWidth(460)
        v = QVBoxLayout(dlg)
        v.addWidget(label("数据文件", "brand"))
        v.addWidget(label(str(self.path)))
        v.addWidget(
            label(
                "程序仅观察所选窗口，不保存实战录屏。选择另一份 SQLite 库后重新启动生效，原库不会被移动。",
                "note",
            )
        )

        def change():
            f, _ = QFileDialog.getOpenFileName(
                dlg, "选择已有数据库", "", "SQLite (*.db *.sqlite *.sqlite3)"
            )
            if f:
                QSettings("yys-iMaster", "desktop").setValue("db", f)
                dlg.accept()

        def reset():
            QSettings("yys-iMaster", "desktop").remove("db")
            dlg.accept()

        v.addLayout(line(button("使用默认位置", reset), button("切换数据库", change, True)))
        dlg.exec()

    def dragEnterEvent(self, e):
        if not self.batch and not self.watch and e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.start_batch([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

    def select(self):
        self.start_batch(QFileDialog.getOpenFileNames(self, "导入录像", "", "视频 (*.mp4)")[0])

    def select_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "选择录像文件夹")
        if folder:
            self.start_batch([folder])

    def start_batch(self, paths):
        if not paths or self.batch or self.watch:
            return
        self.run_batch(Batch(self.path, paths, self.player.text().strip()))

    def run_batch(self, worker):
        self.batch = worker
        self.progress.setRange(0, 0 if isinstance(worker, (Learning, Comparison)) else 100)
        self.progress.show()
        self.batch.message.connect(self.show_progress)
        self.batch.updated.connect(self.reload)
        self.batch.finished.connect(self.batch_done)
        self.control_state()
        self.batch.start()

    def show_progress(self, txt, percent):
        self.note.setText(txt)
        if percent >= 0:
            self.progress.setValue(percent)

    def control_state(self):
        self.add.setEnabled(not self.batch and not self.watch)
        self.folder.setEnabled(not self.batch and not self.watch)
        self.recheck.setEnabled(not self.batch and not self.watch)
        self.study_btn.setEnabled(not self.batch and not self.watch)
        self.compare_btn.setEnabled(not self.batch and not self.watch)
        for w in (self.selector, self.choose):
            w.setEnabled(not self.watch)
        self.launch.setText("停止识别" if self.watch else "开始识别")

    def batch_done(self):
        worker = self.batch
        self.batch = None
        self.progress.hide()
        self.reload()
        self.control_state()
        if worker.errors:
            if isinstance(worker, (Learning, Comparison)):
                with history.library(self.path) as db:
                    self.note.setText(
                        "后台任务中断 · " + usage.brief(db, coach.MODEL, worker.run_id)
                    )
            QMessageBox.warning(self, "后台任务失败", "\n".join(worker.errors))
        worker.deleteLater()

    def stop_watch(self):
        if self.watch:
            self.watch.requestInterruption()
            self.overlay.hide()
            self.launch.setEnabled(False)

    def toggle(self):
        if self.watch:
            self.stop_watch()
            return
        hwnd = self.selector.currentData()
        if not hwnd:
            QMessageBox.information(self, "选择窗口", "先选择运行中的阴阳师窗口。")
            return
        if self.batch:
            self.batch.gate.clear()
        self.overlay.reset()
        self.overlay.show()
        self.watch = live.Watch(hwnd, self.path)
        self.watch.update.connect(self.overlay.display)
        self.watch.failed.connect(self.error)
        self.watch.finished.connect(self.watch_ended)
        self.watch.start()
        self.control_state()

    def error(self, msg):
        self.note.setText("识别已停止 · " + msg)

    def watch_ended(self):
        self.watch.deleteLater()
        self.watch = None
        self.overlay.hide()
        self.launch.setEnabled(True)
        if self.batch:
            self.batch.gate.set()
        self.control_state()

    def closeEvent(self, e):
        if self.batch:
            self.batch.requestInterruption()
            self.batch.gate.set()
        if self.watch:
            self.watch.requestInterruption()
        for t in (self.watch, self.batch):
            if t and not t.wait(2500):
                e.ignore()
                self.note.setText("正在结束后台任务，请稍后再关闭。")
                return
        self.overlay.hide()
        e.accept()


def run(path):
    app = QApplication(sys.argv[:1])
    app.setStyleSheet(STYLE)
    if path == history.DEFAULT_DB:
        path = Path(QSettings("yys-iMaster", "desktop").value("db", str(path)))
    window = MainWindow(path)
    window.show()
    return app.exec()
