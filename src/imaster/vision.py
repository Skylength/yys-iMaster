"""固定位置的视觉信号与名牌 OCR。此层不推断当前局次或胜负归属。"""

import json
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import cv2 as cv
import numpy as np
from rapidfuzz.distance import Levenshtein

RES = Path(__file__).with_name("resources")


def resource(name):
    return json.loads((RES / name).read_text(encoding="utf-8"))


ROSTER = resource("roster.json")
NAMES = {key: name for name, (key, _) in ROSTER.items()}
MAPPING = resource("ocr_map.json")
if (
    not MAPPING.keys().isdisjoint(ROSTER)
    or "" in MAPPING
    or not set(MAPPING.values()) <= ROSTER.keys()
):
    raise ValueError("OCR 映射表与正式名录冲突")
SIGNALS = {
    key: (x, y, w, h, np.array(v, np.float32).reshape(rows, cols))
    for key, (x, y, w, h, cols, rows, v) in resource("signals.json").items()
}
CENTERS = ((418, 346, 275, 203, 132), (864, 935, 1007, 1079, 1150))


def signal(frame, key, offset=0):
    x, y, w, h, ref = SIGNALS[key]
    block = frame[y : y + h, x + offset : x + offset + w]
    if key == "red":
        blue, green, red = cv.split(block.astype(np.float32))
        src = np.clip(red - (blue + green) * 0.5, 0, 90)
    else:
        src = block[:, :, 1]
    tiny = cv.resize(src, ref.shape[::-1], interpolation=cv.INTER_AREA)
    return float(cv.matchTemplate(tiny.astype(np.float32), ref, cv.TM_CCOEFF_NORMED)[0, 0])


def phase(frame):
    if signal(frame, "pick") > 0.80:
        return "pick"
    if signal(frame, "ban") > 0.80:
        return "ban"
    if signal(frame, "doors") > 0.78:
        return "doors"
    return ""


def settlement(frame):
    buttons = signal(frame, "buttons")
    win = max(signal(frame, "winA"), signal(frame, "winB"))
    loss = max(signal(frame, "lossA"), signal(frame, "lossB"))
    # 秒退时只有胜负标题，底部按钮可能根本未出现。
    if max(win, loss) > (0.49 if buttons > 0.45 else 0.74) and abs(win - loss) > 0.12:
        return "win" if win > loss else "loss"
    return None


def has_ban(frame):
    return min(signal(frame, "red"), signal(frame, "red", 1103)) > 0.67


def revealed(frame):
    # 对面头像下方紫色星级条，避开亮起的空框和我方预选牌。
    for i, x in enumerate(CENTERS[1]):
        b, g, r = cv.split(frame[66:81, x - 27 : x + 26].astype(np.int16))
        if np.count_nonzero((b - g > 44) & (r - g > 40) & (b > 97)) < 140:
            return i
    return 5


def plates(frame):
    out = []
    for x in (190, 698):
        block = frame[142:357, x - 25 : x + 26]
        stripe = block[42:105, 11:40, 1]
        if np.mean(stripe > 171) < 0.55 or np.mean(stripe[:, 5:-5] < 100) < 0.035:
            return None
        if block[49:106, 3:6, 1].mean() > 150:
            return None
        out.append(block.copy())
    return out


def portrait(frame, side, slot):
    if slot == 0:
        x = (89, 1192)[side]
        return frame[379:417, x - 18 : x + 18].copy()
    x = CENTERS[side][slot - 1]
    return frame[19:65, x - 27 : x + 27].copy()


def jpeg(img):
    return cv.imencode(".jpg", img, [cv.IMWRITE_JPEG_QUALITY, 94])[1].tobytes()


def decode(blob):
    return cv.imdecode(np.frombuffer(blob, np.uint8), cv.IMREAD_COLOR)


def resolve(raw, mapping=MAPPING):
    word = "".join(unicodedata.normalize("NFKC", raw).split())
    if word in ROSTER:
        return word, "exact"
    if word and word in mapping:
        return mapping[word], "mapped"
    if len(word) >= 2:
        near = [n for n in ROSTER if Levenshtein.distance(word, n, score_cutoff=1) == 1]
        if len(near) == 1:
            return near[0], "candidate"
    return None, "unknown"


@dataclass
class Reading:
    raw: str
    score: float
    name: str | None
    method: str
    plate: bytes
    ms: int


class Reader:
    def __init__(self):
        import rapidocr_onnxruntime
        from rapidocr_onnxruntime.ch_ppocr_rec import TextRecognizer

        model = Path(rapidocr_onnxruntime.__file__).parent / "models/ch_PP-OCRv4_rec_infer.onnx"
        self.rec = TextRecognizer(
            {
                "model_path": str(model),
                "rec_img_shape": [3, 48, 320],
                "rec_batch_num": 6,
                "intra_op_num_threads": 2,
                "inter_op_num_threads": 1,
            }
        )

    def read(self, pair, ms):
        images = [cv.rotate(im[41:187, 11:40], cv.ROTATE_90_COUNTERCLOCKWISE) for im in pair]
        raw, _ = self.rec(images)
        return [
            Reading(txt, round(float(sc), 3), *resolve(txt), jpeg(im), ms)
            for im, (txt, sc) in zip(pair, raw)
        ]


class Portraits:
    """仅使用已核姓名的历史样本。禁选/普通、左/右、水印位置分开比较。"""

    def __init__(self, rows=()):
        self.bank = {}
        for slot, side, key, blob in rows:
            self.add(side, slot, NAMES[key], blob)

    def add(self, side, slot, name, blob):
        items = self.bank.setdefault((side, slot == 0), {}).setdefault(name, [])
        if len(items) >= 16:
            return
        img = decode(blob)
        # 常见皮肤的重复帧不应挤掉其他外观。
        if not any(cv.matchTemplate(img, r, cv.TM_CCOEFF_NORMED)[0, 0] > 0.995 for r in items):
            items.append(img)

    def lookup(self, side, slot, blob):
        image = decode(blob)
        scores = sorted(
            (
                (
                    max(float(cv.matchTemplate(image, r, cv.TM_CCOEFF_NORMED)[0, 0]) for r in refs),
                    name,
                )
                for name, refs in self.bank.get((side, slot == 0), {}).items()
            ),
            reverse=True,
        )
        if (
            scores
            and scores[0][0] > 0.88
            and (len(scores) == 1 or scores[0][0] - scores[1][0] > 0.15)
        ):
            return scores[0][1]
