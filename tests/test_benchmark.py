import unittest
from pathlib import Path
from random import Random

from scara_arm_calibration import evaluate_calibration, solve_calibration
from scara_arm_calibration.__main__ import _load_input
from scripts.benchmark import (
    CHANGED,
    FIT_POSES,
    NOMINAL,
    SHIFTED,
    TEST_POSES,
    benchmark,
    forward,
    observations,
)


class BenchmarkTests(unittest.TestCase):
    def test_holdout_has_distinct_positions_before_adding_noise(self):
        train = {forward(NOMINAL, *pose) for pose in FIT_POSES}
        test = {forward(NOMINAL, *pose) for pose in TEST_POSES}
        self.assertEqual(len(train), 16)
        self.assertEqual(len(test), 36)
        self.assertTrue(train.isdisjoint(test))

    def test_validation_example_matches_first_geometry_trial(self):
        data = _load_input(Path(__file__).resolve().parents[1] / "examples" / "validation.json")
        self.assertEqual(data.unit, "mm")
        self.assertEqual(data.nominal, NOMINAL)
        rng = Random(0)
        for pairs, poses in ((data.observations, FIT_POSES), (data.validation, TEST_POSES)):
            trial = observations(CHANGED, poses, rng)
            self.assertEqual(len(pairs), len(trial))
            for saved, generated in zip(pairs, trial):
                self.assertEqual(saved.target, tuple(round(v, 3) for v in generated.target))
                self.assertEqual(saved.measured, tuple(round(v, 3) for v in generated.measured))

        fit = solve_calibration(data.nominal, data.observations, **data.options)
        self.assertTrue(fit.converged)
        score = evaluate_calibration(data.nominal, fit.arm, data.validation)
        self.assertEqual(round(score.initial_rmse, 4), 1.7672)
        self.assertEqual(round(score.final_rmse, 4), 0.0749)

    def test_reproduces_documented_held_out_rms_errors(self):
        for arm, expected in (
            (CHANGED, (1.7592, 0.9886, 0.0759)),
            (SHIFTED, (0.5029, 0.0734, 0.0758)),
        ):
            with self.subTest(arm=arm):
                self.assertEqual(tuple(round(value, 4) for value in benchmark(arm)), expected)
