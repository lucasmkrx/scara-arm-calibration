"""Command-line interface for SCARA calibration."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass, fields
from math import isfinite
from pathlib import Path
from typing import TypedDict

from .solver import (
    Arm,
    CalibrationResult,
    Observation,
    ValidationResult,
    evaluate_calibration,
    solve_calibration,
)


class _Ranges(TypedDict, total=False):
    length_range: float
    angle_range: float
    base_range: float


@dataclass(frozen=True)
class _CalibrationInput:
    nominal: Arm
    observations: list[Observation]
    validation: list[Observation]
    options: _Ranges
    unit: str


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Prevent a second value from silently overriding a calibration setting."""
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError(f"Duplicate JSON key {key!r}")
        data[key] = value
    return data


def _object(
    value: object,
    label: str,
    required: tuple[str, ...],
    optional: tuple[str, ...] = (),
) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    for key in required:
        if key not in value:
            raise ValueError(f"{label} is missing {key!r}")
    for key in value:
        if key not in required and key not in optional:
            raise ValueError(f"Unknown field {key!r} in {label}")
    return value


def _number(value: object, label: str) -> float:
    # Both integer and decimal JSON literals are decoded as floats in _load_input.
    if not isinstance(value, float) or not isfinite(value):
        raise ValueError(f"{label} must be a finite JSON number")
    return value


def _pair(value: object, label: str) -> tuple[float, float]:
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(f"{label} must be an [x, y] array")
    return _number(value[0], f"{label}[0]"), _number(value[1], f"{label}[1]")


def _observations(entries: object, field: str) -> list[Observation]:
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"{field} must be a nonempty array")
    observations = []
    for index, entry in enumerate(entries):
        label = f"{field}[{index}]"
        item = _object(entry, label, ("target", "measured"))
        observations.append(
            Observation(
                target=_pair(item["target"], f"{label}.target"),
                measured=_pair(item["measured"], f"{label}.measured"),
            )
        )
    return observations


def _load_input(path: Path) -> _CalibrationInput:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"), parse_int=float, object_pairs_hook=_unique_object)
    except RecursionError as exc:
        raise ValueError("Input JSON is nested too deeply") from exc
    data = _object(
        raw,
        "Input",
        ("nominal_arm", "observations"),
        ("unit", "parameter_ranges", "$schema", "validation"),
    )
    if "$schema" in data and (not isinstance(data["$schema"], str) or not data["$schema"].strip()):
        raise ValueError("$schema must be a nonempty string")
    unit = data.get("unit", "units")
    if not isinstance(unit, str) or not unit.strip() or not unit.isprintable():
        raise ValueError("unit must be a nonempty, printable string")

    names = tuple(field.name for field in fields(Arm))
    arm_data = _object(data["nominal_arm"], "nominal_arm", names)
    nominal = Arm(**{name: _number(arm_data[name], f"nominal_arm.{name}") for name in names})
    observations = _observations(data["observations"], "observations")
    validation = []
    if "validation" in data:
        validation = _observations(data["validation"], "validation")
        seen = {o.measured: f"observations[{i}].measured" for i, o in enumerate(observations)}
        for index, pair in enumerate(validation):
            label = f"validation[{index}].measured"
            if pair.measured in seen:
                raise ValueError(f"{label} duplicates {seen[pair.measured]}")
            seen[pair.measured] = label

    ranges = _object(data.get("parameter_ranges", {}), "parameter_ranges", (), ("length", "angle", "base"))
    options: _Ranges = {}
    if "length" in ranges:
        options["length_range"] = _number(ranges["length"], "parameter_ranges.length")
    if "angle" in ranges:
        options["angle_range"] = _number(ranges["angle"], "parameter_ranges.angle")
    if "base" in ranges:
        options["base_range"] = _number(ranges["base"], "parameter_ranges.base")
    return _CalibrationInput(nominal, observations, validation, options, unit)


def _format_number(value: float, places: int = 4, *, signed: bool = False) -> str:
    """Keep small errors visible when the length unit is large."""
    style = "g" if 0 < abs(value) < 10 ** (1 - places) else "f"
    sign = "+" if signed else ""
    return format(value, f"{sign}.{places}{style}")


def _print_metrics(result: CalibrationResult | ValidationResult, unit: str) -> None:
    for label, before, after in (
        ("RMS", result.initial_rmse, result.final_rmse),
        ("Max", result.initial_max_error, result.final_max_error),
    ):
        print(f"{label} position error: {_format_number(before)} -> {_format_number(after)} {unit}")


def _print_report(result: CalibrationResult, unit: str, validation: ValidationResult | None) -> None:
    print(f"Calibration from {len(result.residuals)} XY pairs ({unit})")
    _print_metrics(result, unit)
    print(f"Iterations: {result.iterations}; converged: {result.converged}")
    print("\nFitted parameters")
    for name, value in asdict(result.arm).items():
        suffix = "deg" if name.endswith("angle") else unit
        print(f"  {name:18} {_format_number(value, places=5):>11} {suffix}")
    print("\nFinal XY residuals (predicted - target)")
    for index, (dx, dy) in enumerate(result.residuals, 1):
        x, y = _format_number(dx, signed=True), _format_number(dy, signed=True)
        print(f"  point {index:2}: dx={x}, dy={y} {unit}")
    if validation is not None:
        count = len(validation.residuals)
        print(f"\nHeld-out validation ({count} XY {'pair' if count == 1 else 'pairs'})")
        _print_metrics(validation, unit)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Calibrate a planar two-link SCARA arm from measured and target XY pairs.",
        epilog="Exit status 0 indicates convergence, 1 an unconverged fit, and 2 an input or calculation error.",
    )
    parser.add_argument(
        "--input",
        required=True,
        type=Path,
        help="JSON file of nominal geometry, observations and optional held-out validation pairs",
    )
    parser.add_argument(
        "--json", action="store_true", help="print fitted parameters, errors and history as JSON"
    )
    args = parser.parse_args(argv)
    try:
        data = _load_input(args.input)
        result = solve_calibration(data.nominal, data.observations, **data.options)
        validation = None
        if data.validation:
            try:
                validation = evaluate_calibration(data.nominal, result.arm, data.validation)
            except (ValueError, OverflowError) as exc:
                raise ValueError(f"validation: {exc}") from exc
        if args.json:
            report = {"unit": data.unit, **asdict(result)}
            if validation is not None:
                report["validation"] = asdict(validation)
            print(json.dumps(report, indent=2, allow_nan=False))
        else:
            _print_report(result, data.unit, validation)
    except (OSError, OverflowError, ValueError) as exc:
        parser.exit(2, f"error: {exc}\n")
    return 0 if result.converged else 1


if __name__ == "__main__":
    sys.exit(main())
