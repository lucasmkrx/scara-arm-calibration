import math
import unittest
from dataclasses import replace

from scara_arm_calibration import Arm, Observation, evaluate_calibration

NOMINAL = Arm(220, 220, -49, 166, 150, -50)


class ValidationTests(unittest.TestCase):
    def test_scores_fixed_geometry_without_refitting(self):
        shifted = replace(NOMINAL, base_x=153, base_y=-46)
        observations = [
            Observation(target=(53, 54), measured=(50, 50)),
            Observation(target=(100, 200), measured=(100, 200)),
        ]
        result = evaluate_calibration(NOMINAL, shifted, observations)
        self.assertAlmostEqual(result.initial_rmse, 5 / math.sqrt(2))
        self.assertAlmostEqual(result.initial_max_error, 5)
        self.assertAlmostEqual(result.final_rmse, 5 / math.sqrt(2))
        self.assertAlmostEqual(result.final_max_error, 5)
        self.assertLess(math.dist(result.residuals[0], (0, 0)), 1e-10)
        self.assertLess(math.dist(result.residuals[1], (3, 4)), 1e-10)

    def test_can_report_worse_held_out_error(self):
        point = Observation(target=(150, 175), measured=(150, 175))
        shifted = replace(NOMINAL, base_y=-48)
        result = evaluate_calibration(NOMINAL, shifted, [point])
        self.assertEqual(result.initial_rmse, 0)
        self.assertAlmostEqual(result.final_rmse, 2)

    def test_rejects_empty_invalid_and_unreachable_validation_data(self):
        for data in ([], [Observation((math.nan, 0), (10, 10))], [Observation((0, 0), (1000, 0))]):
            with self.subTest(data=data), self.assertRaises(ValueError):
                evaluate_calibration(NOMINAL, NOMINAL, data)
