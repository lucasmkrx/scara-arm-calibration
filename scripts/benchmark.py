"""Compare XY corrections on synthetic poses withheld from calibration.

Run `python3 scripts/benchmark.py` from the repository root. Each trial repeats
the same joint grids with fresh measurement noise. Test poses lie inside the
training grid, so the scores describe interpolation in this two-link model.
"""

from __future__ import annotations

import sys
from cmath import rect
from dataclasses import replace
from itertools import product
from math import dist, radians, sqrt
from pathlib import Path
from random import Random
from statistics import fmean

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scara_arm_calibration import Arm, Observation, predict_position, solve_calibration  # noqa: E402

NOMINAL = Arm(220, 220, -49, 166, 150, -50)
CHANGED = Arm(220.7, 219.3, -48.5, 165.6, 150.4, -49.7)
SHIFTED = replace(NOMINAL, base_x=150.4, base_y=-49.7)

# Nominal proximal and distal angles in degrees, all on the positive elbow branch.
FIT_POSES = tuple(product((-45, 0, 45, 90), (30, 75, 120, 165)))
TEST_POSES = tuple(product((-30, -15, 15, 30, 60, 75), (45, 60, 90, 105, 135, 150)))
TRIALS = 20
SIGMA_MM = 0.05


def forward(arm: Arm, proximal: float, distal: float) -> tuple[float, float]:
    """Generate XY directly from joint angles, independently of the solver."""
    proximal += arm.proximal_angle - NOMINAL.proximal_angle
    distal += arm.distal_angle - NOMINAL.distal_angle
    tip = (
        complex(arm.base_x, arm.base_y)
        + rect(arm.proximal_length, radians(proximal))
        + rect(arm.distal_length, radians(proximal + distal))
    )
    return tip.real, tip.imag


def observations(arm: Arm, poses: tuple[tuple[int, int], ...], rng: Random) -> list[Observation]:
    """Pair noisy nominal XY with an exact target at the same joint offsets."""
    pairs = []
    for pose in poses:
        x, y = forward(NOMINAL, *pose)
        measured = x + rng.gauss(0, SIGMA_MM), y + rng.gauss(0, SIGMA_MM)
        pairs.append(Observation(target=forward(arm, *pose), measured=measured))
    return pairs


def benchmark(arm: Arm) -> tuple[float, float, float]:
    """Pool held-out RMS errors in mm for raw XY, translation and full calibration."""
    rng = Random(0)  # Both scenarios see identical measurement noise.
    raw = translated = calibrated = 0.0
    for trial in range(TRIALS):
        train = observations(arm, FIT_POSES, rng)
        dx, dy = (fmean(o.target[i] - o.measured[i] for o in train) for i in (0, 1))
        result = solve_calibration(NOMINAL, train)
        if not result.converged:
            raise RuntimeError(f"Calibration failed to converge in trial {trial + 1}")

        for pair in observations(arm, TEST_POSES, rng):
            x, y = pair.measured
            predicted = predict_position(pair.measured, NOMINAL, result.arm)
            raw += dist(pair.measured, pair.target) ** 2
            translated += dist((x + dx, y + dy), pair.target) ** 2
            calibrated += dist(predicted, pair.target) ** 2

    n = TRIALS * len(TEST_POSES)
    return sqrt(raw / n), sqrt(translated / n), sqrt(calibrated / n)


def main() -> None:
    print(f"Synthetic held-out RMS position error (mm), {TRIALS} trials")
    print(
        f"{len(FIT_POSES)} fit and {len(TEST_POSES)} test poses per trial, "
        f"Gaussian noise SD {SIGMA_MM} mm per measured axis"
    )
    print(f"{'Scenario':<20} {'Uncorrected':>12} {'XY offset':>12} {'Six parameters':>16}")
    for label, arm in (("Geometry changes", CHANGED), ("Base shift only", SHIFTED)):
        raw, translated, calibrated = benchmark(arm)
        print(f"{label:<20} {raw:12.4f} {translated:12.4f} {calibrated:16.4f}")


if __name__ == "__main__":
    main()
