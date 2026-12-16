"""Bounded least-squares calibration for a two-link planar SCARA arm.

Measured XY positions are converted to joint angles using the nominal geometry.
The angle change from each nominal end-stop is then held fixed while fitting the
six geometry and end-stop parameters to the target XY positions.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import atan2, cos, degrees, fsum, hypot, isfinite, radians, sin, sqrt
from typing import Sequence


@dataclass(frozen=True)
class Arm:
    """Link lengths, joint references in degrees, and the XY base location."""

    proximal_length: float
    distal_length: float
    proximal_angle: float
    distal_angle: float
    base_x: float
    base_y: float

    def values(self) -> tuple[float, ...]:
        return (
            self.proximal_length,
            self.distal_length,
            self.proximal_angle,
            self.distal_angle,
            self.base_x,
            self.base_y,
        )


@dataclass(frozen=True)
class Observation:
    """An intended target and the measured XY position for the same command."""

    target: tuple[float, float]
    measured: tuple[float, float]


@dataclass(frozen=True)
class ValidationResult:
    """Raw and corrected errors on independently supplied XY pairs."""

    initial_rmse: float
    final_rmse: float
    initial_max_error: float
    final_max_error: float
    residuals: tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class CalibrationResult:
    """Fit diagnostics in the original length unit.

    Residuals are predicted minus target, in input order. The RMS history
    starts at the nominal arm and includes only accepted updates. Convergence
    measures stationarity within the bounds. Assess accuracy on new points
    separately.
    """

    arm: Arm
    initial_rmse: float
    final_rmse: float
    initial_max_error: float
    final_max_error: float
    residuals: tuple[tuple[float, float], ...]
    rmse_history: tuple[float, ...]
    iterations: int
    converged: bool


def _finite_number(value: float) -> bool:
    try:
        return not isinstance(value, bool) and isfinite(value)
    except (TypeError, OverflowError):
        return False


def _validate_arm(arm: Arm, label: str) -> None:
    values = arm.values()
    if not all(map(_finite_number, values)) or min(values[:2]) <= 0:
        raise ValueError(f"{label} arm values must be finite and lengths must be positive")
    if not _finite_number(arm.proximal_length + arm.distal_length):
        raise ValueError(f"{label} reach exceeds the floating-point range")


def _validate_point(point: tuple[float, float]) -> None:
    try:
        valid = len(point) == 2 and _finite_number(point[0]) and _finite_number(point[1])
    except (TypeError, KeyError, IndexError):
        valid = False
    if not valid:
        raise ValueError("Coordinates must be finite XY pairs")


def _inverse_kinematics(point: tuple[float, float], arm: Arm) -> tuple[float, float]:
    dx, dy = point[0] - arm.base_x, point[1] - arm.base_y
    distance = hypot(dx, dy)
    difference = arm.proximal_length - arm.distal_length
    high = arm.proximal_length + arm.distal_length
    if not abs(difference) < distance < high:
        raise ValueError(f"Measured point {point} is outside the nominal arm's reachable workspace")

    # Half-angle forms of the cosine law avoid squaring lengths and losing
    # a small radius to cancellation when the arm is nearly folded.
    outer = sqrt((high - distance) / high)
    total = sqrt(1 + distance / high)
    inner = sqrt((distance - abs(difference)) / high)
    other = sqrt(distance / high + abs(difference) / high)
    left, right = (inner, other) if difference >= 0 else (other, inner)
    distal = 2 * atan2(outer * total, left * right)
    proximal = atan2(dy, dx) - 2 * atan2(outer * left, total * right)
    return degrees(proximal), degrees(distal)


def _joint_offsets(measured: tuple[float, float], nominal: Arm) -> tuple[float, float]:
    proximal, distal = _inverse_kinematics(measured, nominal)
    return proximal - nominal.proximal_angle, distal - nominal.distal_angle


def _forward(
    values: Sequence[float], offsets: tuple[float, float]
) -> tuple[float, float, float, float, float, float]:
    """Return XY and the two link directions used in the analytic Jacobian."""
    proximal_length, distal_length, proximal_angle, distal_angle, base_x, base_y = values
    proximal = radians(proximal_angle + offsets[0])
    combined = radians(proximal_angle + offsets[0] + distal_angle + offsets[1])
    cp, sp, cc, sc = cos(proximal), sin(proximal), cos(combined), sin(combined)
    x = base_x + proximal_length * cp + distal_length * cc
    y = base_y + proximal_length * sp + distal_length * sc
    return x, y, cp, sp, cc, sc


def predict_position(measured: tuple[float, float], nominal: Arm, calibrated: Arm) -> tuple[float, float]:
    """Predict the corrected XY position of a new measured point.

    The measured point is converted to joint angles with the same nominal arm
    and positive distal-angle branch used during fitting.
    """
    _validate_arm(nominal, "Nominal")
    _validate_arm(calibrated, "Calibrated")
    _validate_point(measured)
    prediction = _forward(calibrated.values(), _joint_offsets(measured, nominal))[:2]
    _validate_point(prediction)
    return prediction


def _predict_and_jacobian(
    values: Sequence[float], offsets: Sequence[tuple[float, float]], observations: Sequence[Observation]
) -> tuple[list[float], list[list[float]]]:
    proximal_length, distal_length = values[:2]
    residuals: list[float] = []
    jacobian: list[list[float]] = []
    angle_scale = radians(1.0)
    for offset, observation in zip(offsets, observations):
        x, y, cp, sp, cc, sc = _forward(values, offset)
        residuals.extend((x - observation.target[0], y - observation.target[1]))
        jacobian.append(
            [
                cp,
                cc,
                -angle_scale * (proximal_length * sp + distal_length * sc),
                -angle_scale * distal_length * sc,
                1.0,
                0.0,
            ]
        )
        jacobian.append(
            [
                sp,
                sc,
                angle_scale * (proximal_length * cp + distal_length * cc),
                angle_scale * distal_length * cc,
                0.0,
                1.0,
            ]
        )
    return residuals, jacobian


def _linear_solve(matrix: list[list[float]], rhs: list[float]) -> list[float]:
    """Solve a small dense system with partial pivoting."""
    size = len(rhs)
    rows = [row[:] + [rhs[index]] for index, row in enumerate(matrix)]
    for column in range(size):
        pivot = max(range(column, size), key=lambda index: abs(rows[index][column]))
        if abs(rows[pivot][column]) < 1e-14:
            raise ValueError("Calibration geometry is insufficient to identify six parameters")
        rows[column], rows[pivot] = rows[pivot], rows[column]
        factor = rows[column][column]
        for index in range(column + 1, size):
            ratio = rows[index][column] / factor
            for item in range(column, size + 1):
                rows[index][item] -= ratio * rows[column][item]
    solution = [0.0] * size
    for index in range(size - 1, -1, -1):
        solution[index] = (
            rows[index][size] - sum(rows[index][item] * solution[item] for item in range(index + 1, size))
        ) / rows[index][index]
    return solution


def _metrics(residuals: Sequence[float]) -> tuple[float, float]:
    distances = [hypot(residuals[index], residuals[index + 1]) for index in range(0, len(residuals), 2)]
    rmse = hypot(*distances) / sqrt(len(distances))
    if not isfinite(rmse):
        raise ValueError("Position errors exceed the floating-point range")
    return rmse, max(distances)


def evaluate_calibration(
    nominal: Arm, calibrated: Arm, observations: Sequence[Observation]
) -> ValidationResult:
    """Score a fixed calibration without refitting it.

    Supply one or more pairs set aside before fitting. This function only
    receives the two arms, so the caller controls the train/test split.
    Initial errors compare measured XY with targets. Final residuals are
    corrected XY minus target XY in the original order and length unit.
    """
    if not observations:
        raise ValueError("At least one validation observation is required")
    initial: list[float] = []
    final: list[float] = []
    for observation in observations:
        _validate_point(observation.target)
        px, py = predict_position(observation.measured, nominal, calibrated)
        x, y = observation.measured
        tx, ty = observation.target
        initial.extend((x - tx, y - ty))
        final.extend((px - tx, py - ty))
    initial_rmse, initial_max = _metrics(initial)
    final_rmse, final_max = _metrics(final)
    return ValidationResult(
        initial_rmse,
        final_rmse,
        initial_max,
        final_max,
        tuple((final[i], final[i + 1]) for i in range(0, len(final), 2)),
    )


def _normalize_columns(jacobian: Sequence[Sequence[float]]) -> tuple[list[list[float]], list[float]]:
    """Give length and angle steps comparable effects regardless of input units."""
    columns, scales = [], []
    for column in zip(*jacobian):
        magnitude = hypot(*column)
        if not isfinite(magnitude) or magnitude == 0:
            raise ValueError("Calibration points cannot identify all six parameters")
        columns.append([value / magnitude for value in column])
        scales.append(magnitude)
    return columns, scales


def _check_identifiability(columns: Sequence[Sequence[float]]) -> None:
    """Check normalized Jacobian columns with modified Gram-Schmidt."""
    basis: list[list[float]] = []
    for vector in columns:
        for direction in basis:
            projection = fsum(value * other for value, other in zip(vector, direction))
            vector = [value - projection * other for value, other in zip(vector, direction)]
        remaining = hypot(*vector)
        if remaining < 1e-8:
            raise ValueError("Calibration points cannot identify all six parameters")
        basis.append([value / remaining for value in vector])


def solve_calibration(
    nominal: Arm,
    observations: Sequence[Observation],
    *,
    length_range: float = 10.0,
    angle_range: float = 10.0,
    base_range: float = 10.0,
    max_iterations: int = 200,
) -> CalibrationResult:
    """Fit arm parameters using bounded, damped least squares.

    Supply at least four distinct, reachable measured points on the positive
    distal-angle branch. Ranges bound changes from the nominal arm. Angles use
    degrees and all positions and lengths use one common unit. Invalid inputs
    or a rank-deficient point layout raise ValueError. If the iteration limit
    is reached, the best fit so far is returned with converged=False.
    """
    _validate_arm(nominal, "Nominal")
    values = list(nominal.values())
    if len(observations) < 4:
        raise ValueError("At least four paired observations are required")
    for observation in observations:
        _validate_point(observation.target)
        _validate_point(observation.measured)
    if len({tuple(observation.measured) for observation in observations}) != len(observations):
        raise ValueError("Measured points must be distinct")
    if not all(_finite_number(value) and value > 0 for value in (length_range, angle_range, base_range)):
        raise ValueError("Parameter ranges must be finite and positive")
    if type(max_iterations) is not int or max_iterations < 1:
        raise ValueError("max_iterations must be a positive integer")

    offsets = [_joint_offsets(observation.measured, nominal) for observation in observations]
    ranges = (length_range, length_range, angle_range, angle_range, base_range, base_range)
    lower = [value - width for value, width in zip(values, ranges)]
    upper = [value + width for value, width in zip(values, ranges)]
    if not all(map(_finite_number, lower + upper)):
        raise ValueError("Parameter bounds exceed the floating-point range")
    for i in (0, 1):
        lower[i] = max(lower[i], values[i] * 1e-12)
    residuals, jacobian = _predict_and_jacobian(values, offsets, observations)
    initial_rmse, initial_max_error = _metrics(residuals)
    rmse_history = [initial_rmse]
    arm_scale = max(values[:2])
    damping = 1e-3
    converged = False
    iterations = 0

    for iterations in range(1, max_iterations + 1):
        columns, scales = _normalize_columns(jacobian)
        if iterations == 1:
            _check_identifiability(columns)
        gradient = [fsum(v * r for v, r in zip(column, residuals)) for column in columns]
        # Hold a bound only while the descent direction points out of the box.
        # Solving for the remaining variables lets correlated parameters move.
        free = [
            i
            for i, g in enumerate(gradient)
            if not (values[i] <= lower[i] and g >= 0 or values[i] >= upper[i] and g <= 0)
        ]
        projected = max((abs(gradient[i]) for i in free), default=0.0) / sqrt(len(observations))
        if projected <= 1e-10 * arm_scale:
            converged = True
            break
        normal = [[fsum(a * b for a, b in zip(columns[i], columns[j])) for j in free] for i in free]
        for _ in range(20):
            system = [row[:] for row in normal]
            for index in range(len(free)):
                system[index][index] += damping
            step = _linear_solve(system, [-gradient[i] for i in free])
            candidate = values.copy()
            for i, delta in zip(free, step):
                candidate[i] = min(upper[i], max(lower[i], values[i] + delta / scales[i]))
            trial_residuals, trial_jacobian = _predict_and_jacobian(candidate, offsets, observations)
            trial_rmse, _ = _metrics(trial_residuals)
            if trial_rmse < rmse_history[-1]:
                values, residuals, jacobian = candidate, trial_residuals, trial_jacobian
                rmse_history.append(trial_rmse)
                damping = max(damping / 3, 1e-12)
                break
            damping *= 10
        else:
            # Allow for round-off when the next reduction is unresolvable.
            converged = projected <= 1e-8 * arm_scale
            break

    final_rmse, final_max_error = _metrics(residuals)
    return CalibrationResult(
        Arm(*values),
        initial_rmse,
        final_rmse,
        initial_max_error,
        final_max_error,
        tuple((residuals[i], residuals[i + 1]) for i in range(0, len(residuals), 2)),
        tuple(rmse_history),
        iterations,
        converged,
    )
