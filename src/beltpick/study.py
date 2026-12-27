"""Predefined paired trials. The index is shared across methods, never across splits."""

from .settings import STRATEGIES, Case

SPEEDS = (0.03, 0.06, 0.10)
DELAYS = (0, 100, 200)
SUITES = ("main", "ablation", "static", "stress")


def design(suite):
    if suite in ("main", "ablation"):
        methods = STRATEGIES if suite == "main" else ("no_lead", "no_ff")
        for s, speed in enumerate(SPEEDS):
            for d, delay in enumerate(DELAYS):
                for n in range(10):
                    for method in methods:
                        yield "nominal", Case(1000 + 100 * s + 10 * d + n, speed, delay, method)
    elif suite == "static":
        for n in range(10):
            yield "rest", Case(2000 + n, 0.0, 0)
    elif suite == "stress":
        for n in range(10):
            seed = 3000 + n
            for noise in (0.0, 3.0, 7.0):
                yield f"noise_{int(noise)}mm", Case(seed, 0.1, 200, noise_mm=noise)
            yield "short_occlusion", Case(seed, 0.10, 100, blackout=(0.84, 1.06))
            yield "long_occlusion", Case(seed, 0.10, 100, blackout=(0.84, 1.56))
            yield "late_acceleration", Case(seed, 0.03, 200, speed_step=(1.43, 0.12))
            yield "late_braking", Case(seed, 0.1, 200, speed_step=(1.43, 0.0))
    elif suite == "smoke":
        for method in STRATEGIES:
            yield "demo", Case(402, 0.10, 200, method)
    else:
        raise ValueError("Unknown suite")
