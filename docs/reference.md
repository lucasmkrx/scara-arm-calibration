# SCARA calibration CLI and Python API

Use `python3 -m scara_arm_calibration` to fit a JSON file or call `solve_calibration` from Python. Both interfaces use the same solver and return lengths and positions in the input unit. All angles use degrees.

## Installation and commands

From a [source checkout](https://github.com/lucasmkrx/scara-arm-calibration) with Python 3.10 or newer, run either command without installation.

```bash
python3 -m scara_arm_calibration --input examples/sample.json
python3 -m scara_arm_calibration --input examples/validation.json --json
```

For an installed command, activate a virtual environment and run the following from the repository root.

```bash
python3 -m pip install .
scara-calibrate --input examples/validation.json --json > result.json
```

The installed command takes a path to your own file. The examples live in the source checkout. Use `--help` for a summary.

| Exit status | Meaning |
| --- | --- |
| `0` | The solver converged. Check accuracy separately. |
| `1` | A result was written, but the solver did not converge. |
| `2` | Argument, file, input or calculation error. Read standard error. |

## JSON input format

Start from [sample.json](../examples/sample.json) for fitting alone or [validation.json](../examples/validation.json) to score separate points. Both link to an [editor schema](../examples/input.schema.json). For a copy outside the examples directory, update the relative `$schema` path or remove that optional field.

Supply a UTF-8 JSON object. All numbers must be finite JSON numbers. Duplicate keys, unknown fields, booleans and quoted numbers in numeric fields are rejected.

| Field | Required | Value |
| --- | --- | --- |
| `nominal_arm` | Yes | Object with all six parameters below. |
| `observations` | Yes | Four or more fitting pairs. |
| `validation` | No | One or more pairs scored after fitting. |
| `parameter_ranges` | No | Any subset of `length`, `angle` and `base`. Each omitted bound defaults to 10. |
| `unit` | No | Printable, nonblank label such as `mm`. Defaults to `units`. |
| `$schema` | No | Nonblank string for JSON editors. The CLI never fetches this address. |

### Arm and bounds

| Arm fields | Definition | Bound |
| --- | --- | --- |
| `proximal_length`, `distal_length` | Positive base-to-elbow and elbow-to-tip lengths | ±`length` per link |
| `proximal_angle`, `distal_angle` | Shoulder and relative elbow reference angles in degrees | ±`angle` per joint |
| `base_x`, `base_y` | Base position in the measurement frame | ±`base` per axis |

Each bound is a finite, positive maximum change from nominal. Link lengths remain positive. For example, `"base": 0.5` permits up to 0.5 coordinate units of change independently in X and Y.

### Fitting and validation pairs

Each object contains exactly `target` and `measured`, both arrays of two numbers in X, Y order.

```json
{"target": [50, 50], "measured": [50.4, 49.2]}
```

The CLI checks that no measured XY repeats within or across the two arrays. It also checks nominal reach and whether the fitting layout constrains all six parameters. The schema checks structure, so run the CLI to verify the geometry. Read the [measurement guide](guide.md) before collecting points.

## Python functions and types

Import the following names directly from `scara_arm_calibration`. The data classes are frozen. Use tuples for XY pairs.

- `Arm(proximal_length, distal_length, proximal_angle, distal_angle, base_x, base_y)` stores nominal or fitted parameters. `arm.values()` returns them in that order.
- `Observation(target, measured)` represents one paired command. Named arguments help prevent accidentally reversing the mapping.

### solve_calibration

```text
solve_calibration(nominal, observations, *, length_range=10.0,
                  angle_range=10.0, base_range=10.0,
                  max_iterations=200) -> CalibrationResult
```

Pass an `Arm` and a sequence of `Observation` objects. Ranges correspond to the JSON bounds above. The Python API also accepts a positive integer `max_iterations`. Invalid values, insufficient geometry and unreachable measurements raise `ValueError`. Inspect `result.converged` before using `result.arm`.

### predict_position

```text
predict_position(measured, nominal, calibrated) -> (x, y)
```

Pass a measured XY tuple, the original nominal arm and the fitted arm. The result is the predicted corrected XY. This function cannot infer the commanded XY for a desired endpoint by reversing the input fields.

### evaluate_calibration

```text
evaluate_calibration(nominal, calibrated, observations) -> ValidationResult
```

Pass one or more independently held-out observations. Scoring never updates either arm. This function receives no fitting data, so the caller controls separation from the training set. See the [runnable Python example](../README.md#use-the-python-api).

## Results and error metrics

`--json` serializes the `CalibrationResult` fields plus `unit`. When validation pairs are present, `validation` contains a separate `ValidationResult`. XY tuples become arrays.

| Field | Meaning |
| --- | --- |
| `arm` | Fitted six-parameter arm. Fit only. |
| `initial_rmse`, `final_rmse` | RMS Euclidean position error before and after correction. |
| `initial_max_error`, `final_max_error` | Largest Euclidean error in the corresponding set. |
| `residuals` | Final `[predicted_x − target_x, predicted_y − target_y]` pairs in input order. |
| `rmse_history` | Initial RMS followed by one value per accepted update. Fit only. |
| `iterations` | Outer iterations, which may include a final convergence check. Fit only. |
| `converged` | Whether the solver met its stopping criterion. Fit only. |

For `N` pairs, RMS is `sqrt(sum(dx² + dy²) / N)`. Dividing by `2N` would measure error per coordinate. Maximum error is the largest `hypot(dx, dy)`. All three error measures use the same distance unit as the input.

See [benchmark results and interpretation](validation.md) for worked examples.
