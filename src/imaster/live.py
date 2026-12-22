"""Windows 只读单窗口采集。暂停期间不使用旧帧。"""

import ctypes as ct
import os
import time
from ctypes import wintypes as wt
from queue import Empty, Queue

import numpy as np
from PySide6.QtCore import QThread, Signal

from . import history, vision
from .capture import content_frame
from .draft import Tracker


def windows():
    user = ct.windll.user32
    titles = []

    @ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def visit(hwnd, _):
        pid = wt.DWORD()
        handle = wt.HWND(hwnd)
        user.GetWindowThreadProcessId(handle, ct.byref(pid))
        if pid.value != os.getpid() and user.IsWindowVisible(handle):
            buf = ct.create_unicode_buffer(512)
            if user.GetWindowTextW(handle, buf, len(buf)):
                titles.append((hwnd, buf.value))
        return True

    user.EnumWindows(visit, 0)
    return sorted(titles, key=lambda x: ("阴阳师" not in x[1], x[1]))


def client_area(hwnd, image):
    """WGC 有时包含窗口标题栏，按客户端在可见边框内的偏移裁掉。"""
    hwnd = wt.HWND(hwnd)
    client, outer, pos = wt.RECT(), wt.RECT(), wt.POINT()
    ct.windll.user32.GetClientRect(hwnd, ct.byref(client))
    ct.windll.user32.ClientToScreen(hwnd, ct.byref(pos))
    if ct.windll.dwmapi.DwmGetWindowAttribute(hwnd, 9, ct.byref(outer), ct.sizeof(outer)) == 0:
        h, w = image.shape[:2]
        if abs(outer.right - outer.left - w) <= 2 and abs(outer.bottom - outer.top - h) <= 2:
            y = max(0, pos.y - outer.top)
            x = max(0, pos.x - outer.left)
            image = image[y : y + client.bottom, x : x + client.right]
    if min(image.shape[:2]) < 100:
        return None
    return content_frame(image)


def stream(hwnd, stop):
    from windows_capture import WindowsCapture

    capture = WindowsCapture(window_hwnd=hwnd, cursor_capture=False)
    latest = Queue(maxsize=1)
    closed = False

    @capture.event
    def on_frame_arrived(frame, control):
        if stop():
            control.stop()
            return
        if latest.full():
            try:
                latest.get_nowait()
            except Empty:
                pass
        latest.put_nowait((time.monotonic(), frame.frame_buffer.copy()))

    @capture.event
    def on_closed():
        nonlocal closed
        closed = True

    session = capture.start_free_threaded()
    previous = 0.0
    try:
        while not stop() and not closed and not session.is_finished():
            try:
                stamp, pixels = latest.get(timeout=1.5)
            except Empty:
                yield time.monotonic(), None
                continue
            if stamp - previous < 0.16:
                continue
            previous = stamp
            yield (
                stamp,
                None if ct.windll.user32.IsIconic(wt.HWND(hwnd)) else client_area(hwnd, pixels),
            )
    finally:
        if not session.is_finished():
            session.stop()


class Watch(QThread):
    update = Signal(str, object)
    failed = Signal(str)

    def __init__(self, hwnd, path):
        super().__init__()
        self.hwnd = hwnd
        self.path = path

    def run(self):
        try:
            with history.library(self.path) as db:
                tracker = Tracker(vision.Reader(), vision.Portraits(history.templates(db)))
            last = None
            final_token = None
            show_until = 0
            for stamp, frame in stream(self.hwnd, self.isInterruptionRequested):
                ms = int(stamp * 1000)
                data = None
                if frame is None or np.max(frame[::12, ::12]) < 12:
                    status = "窗口不可用 · 已暂停"
                else:
                    tracker.push(ms, frame)
                    game = tracker.game
                    if game and game.shown == 5 and final_token != game.start_ms:
                        final_token = game.start_ms
                        show_until = ms + 12000
                    if game is None:
                        status = "已连接 · 等待斗技"
                    elif game.shown == 5 and ms < show_until:
                        data = game.state()
                        data.update(shown=5, token=game.start_ms)
                        status = "双方已亮齐"
                    elif tracker.stage == "battle" or ms - tracker.last_bp > 1300:
                        status = "战斗中或画面被遮挡 · 等待翻牌"
                    else:
                        data = game.state()
                        data.update(shown=game.shown, token=game.start_ms)
                        status = "禁选中" if tracker.stage == "ban" else "正在识别"
                if last != (status, data):
                    last = (status, data)
                    self.update.emit(status, data)
        except Exception as ex:  # noqa: BLE001 在主窗口报告采集线程错误
            self.failed.emit(str(ex))
