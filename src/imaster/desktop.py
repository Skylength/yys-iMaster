"""Windows 学习中心和实时置顶助手。"""

import sys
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
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import history, importer, live, stats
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
        v.addWidget(label("频率来自选定录像。仅有一例时只展示当时的翻牌。", "note"))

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
            self.stage.setText("双方已亮齐")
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
        if not groups:
            self.body.setText("暂无相似对局" if self.rows else "请先导入录像或调整参考范围")
            return
        parts = []
        for g in groups:
            parts.append("<b>" + ("顺序相同" if g["kind"] == "exact" else "仅顺序不同") + "</b>")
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
                    if key == "ours" and c["known"]:
                        s += f"　胜 {c['wins']}/{c['known']}"
                    parts.append(s)
            parts.append("")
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
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["局次 / 起点", "禁选 · 我 / 敌", "我方 · 一至五手", "对手 · 一至五手", "结算"]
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
        self.table.setColumnWidth(4, 100)
        self.table.doubleClicked.connect(self.edit_game)
        v.addWidget(self.table, 1)
        v.addLayout(
            line(
                label("双击对局核对名牌。参考范围同时用于右上角的实时助手。", "note"),
                None,
                self.recheck,
                button("核对选中局", self.edit_game),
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
        done = {r["id"] for r in self.sources if r["status"] == "done"}
        self.overlay.rows = [r for r in rows if r["recording_id"] in done]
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
            parts = [
                f"#{r['id']}  ·  {r['seq']} 局\n{clock(r['start_ms'])}",
                ban,
                "—" if history.early(r) else names(r["ours"]),
                "—" if history.early(r) else names(r["theirs"]),
                res + ("\n提前结束" if history.early(r) else "" if history.ready(r) else "\n待核"),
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
        self.batch = Batch(self.path, paths, self.player.text().strip())
        self.progress.show()
        self.batch.message.connect(self.show_progress)
        self.batch.updated.connect(self.reload)
        self.batch.finished.connect(self.batch_done)
        self.control_state()
        self.batch.start()

    def show_progress(self, txt, percent):
        self.note.setText(txt)
        self.progress.setValue(percent)

    def control_state(self):
        self.add.setEnabled(not self.batch and not self.watch)
        self.folder.setEnabled(not self.batch and not self.watch)
        self.recheck.setEnabled(not self.batch and not self.watch)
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
            QMessageBox.warning(self, "导入失败", "\n".join(worker.errors))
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
