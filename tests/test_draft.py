import numpy as np
import pytest

from imaster import vision
from imaster.draft import Slot, Tracker


def reading(raw, score=0.97):
    return vision.Reading(raw, score, *vision.resolve(raw), b"", 123)


def test_roster_and_mapping():
    assert len(vision.ROSTER) == len(vision.NAMES)
    assert vision.resolve(" \n阎 魔 ") == ("阎魔", "exact")
    assert vision.resolve("阁魔") == ("阎魔", "mapped")
    assert vision.resolve("电王酒吞童子") == ("鬼王酒吞童子", "mapped")
    assert vision.resolve("") == (None, "unknown")
    assert vision.resolve("鬼王酒吞童了") == ("鬼王酒吞童子", "candidate")
    assert vision.resolve("电王酒吞童了")[1] == "unknown"


def test_no_guess_or_disputed_reading():
    slot = Slot([reading("阎魔"), reading("阎魔", 0.15)])
    assert slot.choice()[0] is None
    slot.readings.append(reading("阁魔"))
    assert slot.choice()[0] == "阎魔"
    slot.readings.append(reading("千姬"))
    assert slot.choice()[0] is None
    slot.manual = "雨女"
    assert slot.choice() == ("雨女", "manual")
    slot.manual = ""
    assert slot.choice() == (None, "manual")


def test_portrait_is_scoped_and_cannot_overrule_text():
    bank = vision.Portraits()
    data = np.random.default_rng(2).integers(0, 255, (46, 54, 3), dtype=np.uint8)
    img = vision.jpeg(data)
    bank.add(1, 2, "阎魔", img)
    assert bank.lookup(1, 4, img) == "阎魔"
    assert bank.lookup(0, 4, img) is None
    assert bank.lookup(1, 0, img) is None
    slot = Slot([reading("千姬")], portrait_name="阎魔")
    assert slot.choice()[0] is None


@pytest.fixture
def video(monkeypatch):
    state = {"phase": "pick", "count": 0, "result": None}
    monkeypatch.setattr(vision, "phase", lambda im: state["phase"])
    monkeypatch.setattr(vision, "settlement", lambda im: state["result"])
    monkeypatch.setattr(vision, "revealed", lambda im: state["count"])
    monkeypatch.setattr(vision, "plates", lambda im: None)
    monkeypatch.setattr(vision, "has_ban", lambda im: False)
    return Tracker(None), np.full((720, 1280, 3), 60, np.uint8), state


def test_reveal_stays_monotonic_and_resets(video):
    t, frame, state = video
    for ms in range(0, 600, 200):
        t.push(ms, frame)
    assert t.game.mode == "NO_BAN"
    state["count"] = 1
    t.push(600, frame)
    assert t.game.shown == 0
    t.push(800, frame)
    assert t.game.shown == 1
    state["count"] = 0
    t.push(1000, frame)
    assert t.game.shown == 1
    state["phase"] = "doors"
    assert t.push(1200, frame) is None
    state["phase"] = "ban"
    prev = t.push(20000, frame)
    assert prev.result is None and prev.end_ms == 1000
    assert t.game.mode == "BAN" and t.game.shown == 0


def test_abbreviated_ban_needs_actual_settlement(video):
    t, frame, state = video
    state["phase"] = "ban"
    for ms in range(0, 1000, 200):
        t.push(ms, frame)
    state["phase"] = ""
    assert t.push(1000, frame) is None
    state["result"] = "win"
    short = t.push(1200, frame)
    assert short.mode == "BAN" and short.result == "win"
    assert not short.complete()
    assert t.game is None and t.push(1400, frame) is None


def test_midgame_attach_cannot_claim_no_ban(video):
    t, frame, state = video
    state["count"] = 3
    for ms in range(0, 1400, 200):
        t.push(ms, frame)
    assert t.game.mode == "UNKNOWN" and t.game.shown == 3
