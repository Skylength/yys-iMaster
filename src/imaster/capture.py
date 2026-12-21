"""两个帧来源以 1280 × 720 游戏内容区和毫秒时间戳为边界。"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryFile

import cv2
import numpy as np

SIZE = (1280, 720)
FPS = 5
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def executable(tool):
    base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    dirs = [base, Path(os.environ.get("IMASTER_FFMPEG_DIR", "")), Path("D:/ffmpeg/bin")]
    for folder in dirs:
        candidate = folder / f"{tool}.exe"
        if str(folder) != "." and candidate.is_file():
            return str(candidate)
    path = shutil.which(tool)
    if not path:
        raise FileNotFoundError(f"缺少 {tool}，请指定 IMASTER_FFMPEG_DIR 或加入 PATH")
    return path


def fingerprint(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def duration_ms(path):
    cmd = [
        executable("ffprobe"),
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height,duration:format=duration",
        "-of",
        "json",
        str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, creationflags=HIDDEN, check=False)
    if proc.returncode:
        raise ValueError(proc.stderr.decode("utf-8", "replace").strip())
    meta = json.loads(proc.stdout)
    if not meta["streams"]:
        raise ValueError("文件没有视频轨")
    track = meta["streams"][0]
    if abs(track["width"] / track["height"] - 16 / 9) > 0.04:
        raise ValueError("请使用 16∶9 游戏内容区的录像")
    return round(float(track.get("duration") or meta["format"]["duration"]) * 1000)


def video_frames(path):
    """FFmpeg 负责变帧率重采样。关闭生成器时释放进程，解码错误不得当作 EOF。"""
    cmd = [
        executable("ffmpeg"),
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-threads",
        "4",
        "-filter_threads",
        "1",
        "-i",
        str(path),
        "-map",
        "0:v:0",
        "-an",
        "-vf",
        f"fps={FPS},scale=1280:720",
        "-pix_fmt",
        "bgr24",
        "-threads",
        "1",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    size = SIZE[0] * SIZE[1] * 3
    with (
        TemporaryFile() as errors,
        subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errors, creationflags=HIDDEN) as proc,
    ):
        count = 0
        try:
            while data := proc.stdout.read(size):
                if len(data) != size:
                    raise ValueError("视频帧不完整")
                yield count * 1000 // FPS, np.frombuffer(data, np.uint8).reshape(720, 1280, 3)
                count += 1
            if proc.wait() != 0 or count == 0:
                errors.seek(0)
                raise ValueError(errors.read(1024).decode("utf-8", "replace") or "无有效画面")
        finally:
            if proc.poll() is None:
                proc.kill()


def content_frame(img):
    h, w = img.shape[:2]
    tw, th = min(w, round(h * 16 / 9)), min(h, round(w * 9 / 16))
    x, y = (w - tw) // 2, (h - th) // 2
    return cv2.resize(img[y : y + th, x : x + tw, :3], SIZE, interpolation=cv2.INTER_AREA)
