from contextlib import closing
from pathlib import Path

from . import capture, history, vision
from .draft import Tracker


def videos(paths):
    files = []
    for path in map(Path, paths):
        if path.is_dir():
            files.extend(
                sorted(p for p in path.rglob("*") if p.suffix.lower() == ".mp4" and p.is_file())
            )
        else:
            files.append(path)
    return list(dict.fromkeys(p.resolve() for p in files))


def import_video(db, path, *, metadata=None, on_progress=None, checkpoint=None):
    duration = capture.duration_ms(path)
    rid, run = history.start(db, path, capture.fingerprint(path), duration, **(metadata or {}))
    if not run:
        return rid, "duplicate"
    count = seq = 0
    status = "failed"
    try:
        tracker = Tracker(vision.Reader(), vision.Portraits(history.templates(db)))
        with closing(capture.video_frames(path)) as frames:
            for ms, image in frames:
                if checkpoint and not checkpoint():
                    status = "paused"
                    return rid, status
                g = tracker.push(ms, image)
                count += 1
                if g:
                    seq += 1
                    history.store(db, rid, seq, g)
                    for slot, pair in enumerate(g.slots):
                        for side, s in enumerate(pair):
                            name, method = s.choice()
                            if s.icon and method in ("exact", "mapped"):
                                tracker.bank.add(side, slot, name, s.icon)
                if on_progress and (g or count % 100 == 1):
                    on_progress(ms, duration, seq)
        if abs(duration - (ms + 1000 // capture.FPS)) > 2000:
            raise ValueError("解码提前结束，未标为完成")
        last = tracker.finish(ms)
        if last:
            seq += 1
            history.store(db, rid, seq, last)
        status = "done"
        if on_progress:
            on_progress(duration, duration, seq)
        return rid, status
    finally:
        history.finish(db, rid, status, count)
