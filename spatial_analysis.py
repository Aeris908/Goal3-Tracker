"""Spatial statistics from unmodified WRAM XYZ. Pitch markings are configurable estimates."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, asdict
import math


@dataclass(frozen=True)
class Pitch:
    left: float = 128
    right: float = 896
    top: float = 48
    bottom: float = 336
    goal_top: float = 160
    goal_bottom: float = 224
    crossbar: float = 32

    def __post_init__(self):
        if not all(math.isfinite(v) for v in asdict(self).values()):
            raise ValueError("Границы поля должны быть конечными числами")
        if not (self.left < self.right and self.top <= self.goal_top < self.goal_bottom <= self.bottom
                and self.crossbar > 0):
            raise ValueError("Некорректная геометрия поля/ворот")


class SpatialAnalysis:
    def __init__(self, columns=24, rows=12, pitch=None):
        self.columns, self.rows = columns, rows
        self.pitch = pitch or Pitch()
        self.reset()

    def reset(self):
        self.frame = None
        self.previous = None
        self.stamp = None
        self.delta = None
        self.samples = Counter()
        self.grids = {str(i): [[0.0] * self.columns for _ in range(self.rows)] for i in range(13)}
        self.distance = Counter()
        self.outside = Counter()

    def observe(self, frame, stamp):
        previous = self.frame
        gap = stamp - self.stamp if self.stamp is not None else 0
        self.delta = None
        if frame and frame.get("доступна"):
            if previous and 0 < gap <= .5:
                a, b = previous["мяч"], frame["мяч"]
                self.delta = {axis: b[axis] - a[axis] for axis in ("x", "y", "z")}
            self.frame = frame
        else:
            self.frame = None
        self.previous = previous if self.frame and 0 < gap <= .5 else None
        self.stamp = stamp
        return gap if self.previous else 0

    def normalized(self, point):
        p = self.pitch
        return ((point["x"] - p.left) / (p.right - p.left),
                (point["y"] - p.top) / (p.bottom - p.top))

    def accumulate(self, dt):
        if not self.frame:
            self.samples["камера"] += 1
            return
        self.samples["WRAM"] += 1
        for i, point in enumerate([*self.frame["игроки"], self.frame["мяч"]]):
            x, y = self.normalized(point)
            if 0 <= x <= 1 and 0 <= y <= 1:
                self.grids[str(i)][min(self.rows - 1, int(y * self.rows))][min(self.columns - 1, int(x * self.columns))] += dt
            else:
                self.outside[str(i)] += 1
            if self.previous and dt > 0:
                old = self.previous["мяч"] if i == 12 else self.previous["игроки"][i]
                distance = math.hypot(point["x"] - old["x"], point["y"] - old["y"])
                # Reject teleports/loading/screens, not an estimate of real-world metres.
                if distance <= 96:
                    self.distance[str(i)] += distance

    def projected_on_target(self, direction):
        if not self.frame or not self.delta or abs(self.delta["x"]) < .01:
            return None
        ball, d, p = self.frame["мяч"], self.delta, self.pitch
        goal_x = p.right if direction == "право" else p.left
        steps = (goal_x - ball["x"]) / d["x"]
        if steps < 0:
            return False
        y = ball["y"] + steps * d["y"]
        # Linear prediction is an estimate; gravity/ricochets can change the result.
        z = max(0, ball["z"] + steps * d["z"])
        return p.goal_top <= y <= p.goal_bottom and z <= p.crossbar

    def report(self):
        return {"источник": "WRAM" if self.samples["WRAM"] and not self.samples["камера"] else
                "смешанный" if self.samples["WRAM"] else "камера (оценка)",
                "кадры_источников": dict(self.samples), "границы": asdict(self.pitch),
                "геометрия_подтверждена": False, "единица_теплокарт": "секунды наблюдения",
                "единица_дистанции": "координатные единицы игры",
                "дистанции": {k: round(v, 3) for k, v in self.distance.items()},
                "вне_разметки": dict(self.outside), "теплокарты": self.grids}
