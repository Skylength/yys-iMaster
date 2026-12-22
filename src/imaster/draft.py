"""流式翻牌识别。每一侧有六个位置，0 为禁选，1..5 为实际翻牌。"""

from collections import Counter
from dataclasses import dataclass, field

from . import vision


@dataclass
class Slot:
    readings: list[vision.Reading] = field(default_factory=list)
    icon: bytes | None = None
    manual: str | None = None
    portrait_name: str | None = None

    def choice(self):
        if self.manual is not None:
            return self.manual or None, "manual"
        direct = [r for r in self.readings if r.method in ("exact", "mapped") and r.score >= 0.53]
        votes = Counter(r.name for r in direct)
        if len(votes) == 1 and len(direct) >= 2:
            return direct[0].name, direct[0].method
        if self.portrait_name and all(
            not r.name or r.name == self.portrait_name for r in self.readings
        ):
            return self.portrait_name, "portrait"
        return None, "unknown"

    def bind(self, bank, side, slot, frame):
        self.icon = vision.jpeg(vision.portrait(frame, side, slot))
        if not self.choice()[0]:
            self.portrait_name = bank.lookup(side, slot, self.icon)


@dataclass
class Match:
    start_ms: int
    end_ms: int = 0
    mode: str = "UNKNOWN"
    result: str | None = None
    shown: int = 0
    slots: list = field(default_factory=lambda: [[Slot(), Slot()] for _ in range(6)])

    def state(self):
        names = [[s.choice()[0] for s in pair] for pair in self.slots]
        return {
            "mode": self.mode,
            "bans": names[0],
            "ours": [r[0] for r in names[1:]],
            "theirs": [r[1] for r in names[1:]],
            "result": self.result,
        }

    def complete(self):
        start = 1 if self.mode == "NO_BAN" else 0
        return self.mode != "UNKNOWN" and all(s.choice()[0] for p in self.slots[start:] for s in p)


class Tracker:
    def __init__(self, reader, bank=None):
        self.reader = reader
        self.bank = bank or vision.Portraits()
        self.game = None
        self.last_bp = -100000
        self.stage = ""
        self.draft_count = 0
        self.candidate = -1
        self.streak = 0
        self.clean_start = 0
        self.red = 0
        self.last_sample = -10000
        self.turn = -1

    def finish(self, ms):
        match = self.game
        count = self.draft_count
        self.__init__(self.reader, self.bank)
        if (
            match
            and count >= (3 if match.result else 6)
            and (
                match.shown
                or match.result
                or any(s.readings for pair in match.slots[1:] for s in pair)
            )
        ):
            match.end_ms = ms
            return match

    def push(self, ms, frame):
        phase = vision.phase(frame)
        if phase not in ("pick", "ban"):
            if self.game:
                if phase == "doors" and self.game.shown == 4 and self.game.complete():
                    self.game.shown = 5
                if ms - self.last_bp > 2500:
                    self.stage = "battle"
                result = vision.settlement(frame)
                if result:
                    self.game.result = result
                    return self.finish(ms)
            return None

        previous = None
        if self.game and (
            ms - self.last_bp > 12000 or (phase == "ban" and ms - self.last_bp > 2500)
        ):
            previous = self.finish(self.last_bp)
        if not self.game:
            self.game = Match(ms)
        g = self.game
        self.draft_count += 1
        self.last_bp = ms
        self.stage = phase
        if phase == "ban":
            g.mode = "BAN"
            slot = 0
        else:
            count = vision.revealed(frame)
            red = vision.has_ban(frame)
            if red:
                self.red += 1
                if self.red >= 2:
                    g.mode = "BAN"
            elif count == 0 and frame[61:84, 844:880, 2].mean() > 35:
                self.clean_start += 1
                if g.mode == "UNKNOWN" and self.clean_start >= 3:
                    g.mode = "NO_BAN"
            if count == self.candidate:
                self.streak += 1
            else:
                self.streak = 1
                self.candidate = count
            if self.streak >= 2 and count > g.shown:
                g.shown = count
                for pos in range(1, count + 1):
                    for side, s in enumerate(g.slots[pos]):
                        if s.icon is None:
                            s.bind(self.bank, side, pos, frame)
            if red and g.mode == "BAN":
                for side, s in enumerate(g.slots[0]):
                    if not s.icon:
                        s.bind(self.bank, side, 0, frame)
            slot = count + 1
            if count < g.shown or count == 5:
                return previous

        pair = g.slots[slot]
        if len(pair[0].readings) < 4 and (slot != self.turn or ms - self.last_sample >= 300):
            plates = vision.plates(frame)
            if plates:
                self.last_sample = ms
                self.turn = slot
                for s, r in zip(pair, self.reader.read(plates, ms)):
                    s.readings.append(r)
        return previous
