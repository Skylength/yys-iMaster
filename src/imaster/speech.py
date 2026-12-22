"""本机中文语音转写。模型按需获取，音轨、原片不发往远端。"""

import ctypes
import hashlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from urllib.request import urlopen

import numpy as np

from . import capture, history

RATE = 16000
MODEL_DIR = history.DEFAULT_DB.parent / "models" / "sense-voice-2024-07-17"
BASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
PACK = "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17"
VAD = "silero_vad.onnx"
FILES = ("model.int8.onnx", "tokens.txt", VAD)
HASHES = {
    PACK + ".tar.bz2": "7d1efa2138a65b0b488df37f8b89e3d91a60676e416f515b952358d83dfd347e",
    VAD: "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6",
}


def install(cache=None):
    """只从指定的发布包读取模型文件，校验内容后写入本地缓存。"""
    if all((MODEL_DIR / f).is_file() for f in FILES):
        return
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=MODEL_DIR) as tmp:
        root = Path(tmp)
        for name, digest in HASHES.items():
            dest = root / name
            if cache:
                shutil.copyfile(Path(cache) / name, dest)
            else:
                with urlopen(BASE + name, timeout=90) as response, dest.open("wb") as out:
                    shutil.copyfileobj(response, out)
            with dest.open("rb") as src:
                if hashlib.file_digest(src, "sha256").hexdigest() != digest:
                    raise ValueError("语音模型文件校验失败，请确认下载来源")
        with tarfile.open(root / (PACK + ".tar.bz2"), "r|bz2") as archive:
            for member in archive:
                name = Path(member.name).name
                if (
                    member.name == PACK + "/" + name
                    and name in (*FILES[:2], "LICENSE")
                    and member.isfile()
                ):
                    with archive.extractfile(member) as src, (root / name).open("wb") as out:
                        shutil.copyfileobj(src, out)
        for name in ("LICENSE", *FILES):
            (root / name).replace(MODEL_DIR / name)


def audio(path, start_ms, end_ms):
    args = [
        capture.executable("ffmpeg"),
        "-nostdin",
        "-loglevel",
        "error",
        "-ss",
        str(start_ms / 1000),
        "-i",
        str(path),
        "-t",
        str((end_ms - start_ms) / 1000),
        "-map",
        "0:a:0?",
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(RATE),
        "-f",
        "s16le",
        "pipe:1",
    ]
    res = subprocess.run(args, capture_output=True, creationflags=capture.HIDDEN, check=False)
    if res.returncode:
        error = res.stderr.decode("utf-8", "replace")
        if "does not contain any stream" in error:
            return np.empty(0, np.float32)
        raise ValueError(error[:250])
    return np.frombuffer(res.stdout, dtype="<i2").astype(np.float32) / 32768.0


class Transcriber:
    def __init__(self):
        if sys.platform == "win32":
            import onnxruntime

            # sherpa 会优先加载 System32 的旧版 DLL。固定用项目随附的 Runtime。
            self._runtime = ctypes.WinDLL(
                str(Path(onnxruntime.__file__).parent / "capi" / "onnxruntime.dll")
            )
        import sherpa_onnx as sherpa

        self.rec = sherpa.OfflineRecognizer.from_sense_voice(
            model=str(MODEL_DIR / FILES[0]),
            tokens=str(MODEL_DIR / FILES[1]),
            language="zh",
            use_itn=True,
            num_threads=3,
        )
        self.cfg = sherpa.VadModelConfig()
        vad = self.cfg.silero_vad
        vad.model = str(MODEL_DIR / VAD)
        vad.min_silence_duration = 0.52
        vad.min_speech_duration = 0.35
        vad.max_speech_duration = 13
        self.cfg.sample_rate = RATE

    def transcribe(self, path, start_ms, end_ms):
        import sherpa_onnx as sherpa

        samples = audio(path, start_ms, end_ms)
        vad = sherpa.VoiceActivityDetector(self.cfg, buffer_size_in_seconds=30)
        out = []
        step = self.cfg.silero_vad.window_size
        for offset in range(0, len(samples), step):
            vad.accept_waveform(samples[offset : offset + step])
            if offset + step >= len(samples):
                vad.flush()
            while not vad.empty():
                segment = vad.front
                wave = segment.samples
                stream = self.rec.create_stream()
                stream.accept_waveform(RATE, wave)
                self.rec.decode_stream(stream)
                text = stream.result.text.strip()
                if text:
                    out.append(
                        {
                            "ms": start_ms + segment.start * 1000 // RATE,
                            "until": min(
                                end_ms, start_ms + (segment.start + len(wave)) * 1000 // RATE
                            ),
                            "text": text,
                        }
                    )
                vad.pop()
        return out
