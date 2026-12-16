import math
import unittest

from scara_arm_calibration import Arm, Observation, predict_position, solve_calibration
from scara_arm_calibration.solver import _predict_and_jacobian

NOMINAL = Arm(220, 220, -49, 166, 150, -50)
MEASURED = (
    (50.4, 49.2),
    (49.1, 248.7),
    (249.1, 249.7),
    (250.6, 49.3),
    (150, 325),
    (100, 175),
)


def forward(arm, proximal_degrees, distal_degrees):
    proximal = math.radians(proximal_degrees)
    combined = math.radians(proximal_degrees + distal_degrees)
    return (
        arm.base_x + arm.proximal_length * math.cos(proximal) + arm.distal_length * math.cos(combined),
        arm.base_y + arm.proximal_length * math.sin(proximal) + arm.distal_length * math.sin(combined),
    )


class SolverTests(unittest.TestCase):
    def test_recovers_known_geometry_from_synthetic_pairs(self):
        # Generate both sets from known angles, independently of the solver's IK.
        actual = Arm(220.7, 219.3, -48.5, 165.6, 150.4, -49.7)
        poses = [(-140, 30), (-60, 120), (-5, 42), (30, 90), (80, 155), (150, 70)]
        observations = [
            Observation(forward(actual, p + 0.5, d - 0.4), forward(NOMINAL, p, d)) for p, d in poses
        ]

        result = solve_calibration(NOMINAL, observations)

        self.assertTrue(result.converged)
        self.assertLess(result.final_rmse, 1e-5)
        for estimate, expected in zip(result.arm.values(), actual.values()):
            self.assertAlmostEqual(estimate, expected, places=3)
        held_out = predict_position(forward(NOMINAL, 75, 65), NOMINAL, result.arm)
        self.assertLess(math.dist(held_out, forward(actual, 75.5, 64.6)), 1e-5)

    def test_analytic_jacobian_matches_central_differences(self):
        values = list(NOMINAL.values())
        offsets = [(38, -70), (-15, -10)]
        observations = [Observation(point, point) for point in MEASURED[:2]]
        _, jacobian = _predict_and_jacobian(values, offsets, observations)
        h = 1e-4
        for column in range(6):
            plus, minus = values.copy(), values.copy()
            plus[column] += h
            minus[column] -= h
            high, _ = _predict_and_jacobian(plus, offsets, observations)
            low, _ = _predict_and_jacobian(minus, offsets, observations)
            for row, a, b in zip(jacobian, high, low):
                self.assertAlmostEqual(row[column], (a - b) / (2 * h), places=7)

    def test_length_unit_does_not_change_fit(self):
        def fit(scale):
            arm = Arm(220 * scale, 220 * scale, -49, 166, 150 * scale, -50 * scale)
            observations = [
                Observation(((x + 1) * scale, (y - 2) * scale), (x * scale, y * scale)) for x, y in MEASURED
            ]
            return solve_calibration(arm, observations, length_range=10 * scale, base_range=10 * scale)

        for scale in (1, 1e-6, 1e160):
            with self.subTest(scale=scale):
                result = fit(scale)
                self.assertTrue(result.converged)
                self.assertLess(result.final_rmse / scale, 1e-6)
                self.assertAlmostEqual(result.initial_rmse / scale, math.sqrt(5))
                self.assertAlmostEqual(result.arm.base_x / scale, 151, places=5)
                self.assertAlmostEqual(result.arm.base_y / scale, -52, places=5)

    def test_reoptimizes_free_parameters_at_a_bound(self):
        observations = [Observation((x + 1, y), (x, y)) for x, y in MEASURED[:4]]
        result = solve_calibration(NOMINAL, observations, base_range=0.1)
        self.assertTrue(result.converged)
        self.assertEqual(result.arm.base_x, NOMINAL.base_x + 0.1)
        self.assertAlmostEqual(result.arm.base_y, NOMINAL.base_y, places=6)
        self.assertLess(result.final_rmse, 0.5)
        self.assertEqual(result.rmse_history[0], result.initial_rmse)
        self.assertEqual(result.rmse_history[-1], result.final_rmse)
        for before, after in zip(result.rmse_history, result.rmse_history[1:]):
            self.assertLess(after, before)
        distances = []
        for obs, (dx, dy) in zip(observations, result.residuals):
            x, y = predict_position(obs.measured, NOMINAL, result.arm)
            self.assertAlmostEqual(dx, x - obs.target[0])
            self.assertAlmostEqual(dy, y - obs.target[1])
            distances.append(math.hypot(dx, dy))
        self.assertAlmostEqual(result.final_rmse, math.sqrt(sum(d**2 for d in distances) / len(distances)))
        self.assertAlmostEqual(result.final_max_error, max(distances))

    def test_iteration_limit_keeps_best_accepted_fit(self):
        observations = [Observation((x + 1, y), (x, y)) for x, y in MEASURED]
        result = solve_calibration(NOMINAL, observations, max_iterations=1)
        self.assertFalse(result.converged)
        self.assertEqual(result.iterations, 1)
        self.assertLess(result.final_rmse, result.initial_rmse)

    def test_rejects_unreachable_points(self):
        observations = [Observation((0, 0), (700 + i, 0)) for i in range(4)]
        with self.assertRaisesRegex(ValueError, "reachable workspace"):
            solve_calibration(NOMINAL, observations)

    def test_round_trip_near_workspace_boundaries(self):
        for arm, radius in (
            (NOMINAL, 1e-6),
            (NOMINAL, 440 - 1e-6),
            (Arm(180, 220, 0, 0, 0, 0), 40 + 1e-6),
            (Arm(220, 180, 0, 0, 0, 0), 40 + 1e-6),
        ):
            with self.subTest(arm=arm, radius=radius):
                measured = (arm.base_x, arm.base_y - radius)
                prediction = predict_position(measured, arm, arm)
                self.assertLess(math.dist(prediction, measured), 1e-10)

    def test_prediction_rejects_workspace_boundaries_and_invalid_arms(self):
        arm = Arm(180, 220, 0, 0, 0, 0)
        for point in ((0, 0), (40, 0), (0, 400)):
            with self.assertRaisesRegex(ValueError, "reachable workspace"):
                predict_position(point, arm, arm)
        invalid = Arm(220, -1, 0, 0, 0, 0)
        for nominal, calibrated in ((invalid, arm), (arm, invalid)):
            with self.assertRaisesRegex(ValueError, "positive"):
                predict_position((150, 0), nominal, calibrated)

    def test_rejects_unidentifiable_layout(self):
        observations = []
        for angle in (0, 30, 60, 90):
            measured = (
                NOMINAL.base_x + 300 * math.cos(math.radians(angle)),
                NOMINAL.base_y + 300 * math.sin(math.radians(angle)),
            )
            observations.append(Observation(measured, measured))
        with self.assertRaisesRegex(ValueError, "identify"):
            solve_calibration(NOMINAL, observations)

    def test_rejects_insufficient_and_duplicate_points(self):
        point = Observation((50, 50), (50.4, 49.2))
        with self.assertRaisesRegex(ValueError, "At least four"):
            solve_calibration(NOMINAL, [point] * 3)
        with self.assertRaisesRegex(ValueError, "distinct"):
            solve_calibration(NOMINAL, [point] * 4)

    def test_rejects_invalid_geometry_and_ranges(self):
        observations = [Observation(point, point) for point in MEASURED[:4]]
        for bad in (0, -1, True, "20", None, math.inf, math.nan, 10**400):
            with self.subTest(value=bad):
                with self.assertRaisesRegex(ValueError, "positive"):
                    solve_calibration(Arm(bad, 220, -49, 166, 150, -50), observations)
                with self.assertRaisesRegex(ValueError, "positive"):
                    solve_calibration(NOMINAL, observations, length_range=bad)
        for limit in (0, -1, 0.5, True):
            with self.assertRaisesRegex(ValueError, "positive integer"):
                solve_calibration(NOMINAL, observations, max_iterations=limit)

    def test_rejects_malformed_and_nonfinite_coordinates(self):
        observations = [Observation(point, point) for point in MEASURED[:4]]
        for bad in (
            None,
            (0,),
            (0, 1, 2),
            (0, math.inf),
            (math.nan, 0),
            (True, 100),
            (None, 100),
            ("1", 100),
        ):
            with self.subTest(point=bad):
                with self.assertRaisesRegex(ValueError, "finite XY pairs"):
                    solve_calibration(NOMINAL, observations + [Observation(bad, MEASURED[4])])
                with self.assertRaisesRegex(ValueError, "finite XY pairs"):
                    predict_position(bad, NOMINAL, NOMINAL)


if __name__ == "__main__":
    unittest.main()
