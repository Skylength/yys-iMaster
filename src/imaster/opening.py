"""从开战大卡定位行动条，只记录稳定可见的头像变化。"""

from collections import deque

import cv2 as cv
import numpy as np

from . import vision

CENTERS = (574, 464, 355, 245, 136, 705, 814, 924, 1033, 1143)
ANGLES = np.arange(84) * np.pi / 42
RING = np.rint(34 * np.sin(ANGLES)).astype(int), np.rint(34 * np.cos(ANGLES)).astype(int)
STEP = 200


def cards(image):
    return [
        [
            cv.resize(image[60:165, x - 48 : x + 48], None, fx=z, fy=z, interpolation=cv.INTER_AREA)
            for z in (0.57, 0.61, 0.65, 0.69, 0.73)
        ]
        for x in CENTERS
    ]


def actor(image, deck):
    area = image[390:504, 1186:]
    circles = cv.HoughCircles(
        cv.cvtColor(area, cv.COLOR_BGR2GRAY),
        cv.HOUGH_GRADIENT,
        dp=1,
        minDist=28,
        param1=95,
        param2=39,
        minRadius=34,
        maxRadius=41,
    )
    if circles is None:
        return None
    for x, y, _ in np.rint(circles[0]).astype(int):
        x, y = x + 1186, y + 390
        if not (1231 <= x <= 1240 and 426 <= y <= 459):
            continue
        ring = image[y + RING[0], x + RING[1]].astype(np.int16)
        side = int(np.mean(ring[:, 2] - ring[:, 1] > 65) > 0.33)
        face = image[y - 21 : y + 21, x - 21 : x + 21]
        scores = [
            max(cv.minMaxLoc(cv.matchTemplate(c, face, cv.TM_CCOEFF_NORMED))[1] for c in card)
            for card in deck[5 * side : 5 * side + 5]
        ]
        best, runner = sorted(scores, reverse=True)[:2]
        if best >= 0.70 and best - runner >= 0.12:
            return side, scores.index(best) + 1, round(best, 3)
    return None


def confirm(window, events, ms, candidate):
    """连续三个采样点匹配同一侧、同一席位才入库。停留时不重复计数。"""
    if not candidate:
        window.clear()
        return
    side, slot, score = candidate
    if window and window[-1][1:3] != (side, slot):
        window.clear()
    window.append((ms, side, slot, score))
    if len(window) < 3:
        return
    if events and (events[-1]["side"], events[-1]["slot"]) == (side, slot):
        return
    events.append(
        {"ms": window[0][0], "side": side, "slot": slot, "score": min(x[3] for x in window)}
    )


def panel(frame):
    """仅取战场，去掉顶部标识、聊天和礼物区域。"""
    im = frame[84:710, 130:1280].copy()
    im[258:, :400] = 0
    return cv.resize(im, (600, 326), interpolation=cv.INTER_AREA)


def storyboard(views, events):
    if not views:
        return [], None
    chosen = set()
    for event in events[:4]:
        ms = event["ms"]
        for target in (ms, ms + 1200):
            chosen.add(min(views, key=lambda t: abs(t - target)))
    for frac in (0.10, 0.30, 0.50, 0.70, 0.92, 0.20, 0.40, 0.60, 0.80):
        if len(chosen) >= 8:
            break
        chosen.add(list(views)[round(frac * (len(views) - 1))])
    times = sorted(chosen)
    out = np.zeros((((len(times) + 1) // 2) * 326, 1200, 3), np.uint8)
    for i, ms in enumerate(times):
        y, x = (i // 2) * 326, (i % 2) * 600
        p = out[y : y + 326, x : x + 600]
        p[:] = views[ms]
        cv.rectangle(p, (0, 0), (60, 29), (0, 0, 0), -1)
        cv.putText(p, f"F{i + 1}", (6, 22), 0, 0.72, (0, 255, 255), 2)
    return times, cv.imencode(".jpg", out, [cv.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()


def observe(path, anchor, stop_ms):
    """仅在第五手名牌之后找拉门。按视频时间戳换算，避开禁选阶段的拉门。"""
    cap = cv.VideoCapture(str(path), cv.CAP_FFMPEG)
    if not cap.isOpened():
        raise ValueError("无法读取录像")
    events = []
    views = {}
    window = deque(maxlen=3)
    deck = None
    door = None
    battle = None
    streak = 0
    start = max(anchor - 600, 0)
    try:
        cap.set(cv.CAP_PROP_POS_MSEC, start)
        for ms in range(start, min(stop_ms, start + 75000), STEP):
            if battle is not None and ms - battle >= 30000:
                break
            if door is None and ms >= start + 40000:
                break
            while cap.grab():
                actual = cap.get(cv.CAP_PROP_POS_MSEC)
                if actual >= ms - 10:
                    break
            else:
                break
            ok, img = cap.retrieve()
            if not ok:
                break
            if img.shape[:2] != (720, 1280):
                img = cv.resize(img, (1280, 720))
            if battle is None:
                if vision.signal(img, "doors") > 0.78:
                    streak += 1
                    if streak >= 3:
                        if door is None:
                            door = ms - 2 * STEP
                        if ms - door <= 2000:
                            deck = cards(img)
                    continue
                streak = 0
                if door is None:
                    continue
                battle = ms
            confirm(window, events, ms, actor(img, deck))
            if (ms - battle) % 400 == 0:
                views[ms] = panel(img)
    finally:
        cap.release()
    times, jpeg = storyboard(views, events)
    return {"start_ms": battle, "actors": events, "frames": times}, jpeg
