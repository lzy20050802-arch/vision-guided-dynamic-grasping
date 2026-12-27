"""Dimensions in metres, timing in simulation seconds."""

from dataclasses import dataclass
from typing import Literal

DT = 0.002
CONTROL = 0.01
FPS = 30
WIDTH, HEIGHT = 512, 336
DECK = 0.075
HALF = 0.020
TAG_Z = DECK + 2 * HALF
LANE = 0.485
MARKS = ((0.344, -0.31), (0.344, 0.23), (0.626, 0.23), (0.626, -0.31))
BINS = {"red": (0.222, -0.334), "blue": (0.222, 0.334)}
FLOOR = 0.023
BIN_HALF = 0.074
STRATEGIES = ("snapshot", "feedback", "predict")
SEED_Q = (0.0, -0.45, 0.0, -2.24, 0.0, 1.79, 0.785398163)
STANDBY = (0.393, -0.075, 0.293)


@dataclass(frozen=True)
class Case:
    seed: int = 0
    speed: float = 0.06
    delay_ms: int = 100
    method: Literal["snapshot", "feedback", "predict", "no_ff", "no_lead"] = "predict"
    noise_mm: float = 1.0
    blackout: tuple[float, float] | None = None
    speed_step: tuple[float, float] | None = None

    def __post_init__(self):
        if self.method not in (*STRATEGIES, "no_ff", "no_lead"):
            raise ValueError("Unknown control method")
        if not 0 <= self.speed <= 0.12 or not 0 <= self.delay_ms <= 500:
            raise ValueError("Speed must be 0..0.12 m/s, delay must be 0..500 ms")
        if not 0 <= self.noise_mm <= 15 or self.seed < 0:
            raise ValueError("Invalid noise or random seed")
        if self.speed_step and not (0 <= self.speed_step[0] and 0 <= self.speed_step[1] <= 0.12):
            raise ValueError("Invalid command step")
        if self.blackout and not (0 <= self.blackout[0] < self.blackout[1]):
            raise ValueError("Invalid camera outage")
