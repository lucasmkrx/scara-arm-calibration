# SCARA arm calibration in Python

**SCARA Arm Calibration** is an open-source Python library and command-line tool for calibrating a planar, two-link robot arm from measured and target XY positions. It uses bounded least squares to estimate both link lengths, both joint reference angles and the base X and Y coordinates. You can test the fitted correction on separate points without refitting.

[Lucas Marques](https://lucasgmarques.com/) developed the original solver at AMBOTS for multi-robot 3D printing. It helped align SCARA print heads on a shared build surface. His [SCARA calibration case study](https://lucasgmarques.com/projects/scara) includes an interactive arm model and before-and-after print traces.

[Calibration guide](docs/guide.md) · [CLI and Python API](docs/reference.md) · [Accuracy and benchmarks](docs/validation.md)

[Interactive XY offset example](https://lucasgmarques.com/articles/scara-calibration)

## Run your first calibration

Use Python 3.10 or newer. The solver runs directly from a clone with **no runtime dependencies**.

```bash
git clone https://github.com/lucasmkrx/scara-arm-calibration.git
cd scara-arm-calibration
python3 -m scara_arm_calibration --input examples/validation.json
```

The [synthetic example](examples/validation.json) uses 16 positions to fit the model. The last lines show what happened at 36 **different** positions.

```text
Held-out validation (36 XY pairs)
RMS position error: 1.7672 -> 0.0749 mm
Max position error: 2.2644 -> 0.1507 mm
```

These numbers describe one simulation. Your robot’s accuracy depends on its mechanics, measurement quality and how well the model describes the workspace. The [original four-point example](examples/sample.json) is also available for testing the CLI.

Add `--json` for machine-readable results. To install the console command in a virtual environment, run `python3 -m pip install .` and then `scara-calibrate --input examples/validation.json --json`.

## How do I calibrate my own SCARA arm?

1. Copy the [example input](examples/validation.json). Enter your nominal link lengths, joint references in degrees and base XY. Use one length unit throughout.
2. Pair each intended `target` with the `measured` endpoint for that command. Use at least four distinct measured positions across several directions **and** distances from the base.
3. Put fitting pairs in `observations`. Reserve other positions in `validation` before fitting. Set realistic bounds in `parameter_ranges`.
4. Run the command with your file. Check convergence, fitted values, residuals and held-out errors against your application’s tolerance.

The algorithm infers angles from each measured point using nominal inverse kinematics on the positive elbow-angle branch. It fits a **measured-to-target XY correction**. The fitted geometry may differ from physical dimensions. The program does not command motors or calibrate Z, orientation, backlash or compliance.

![Planar SCARA model with base position, two link lengths and positive joint angles](docs/figures/01-kinematic-model.svg)

Read the [measurement and kinematics guide](docs/guide.md) for coordinate conventions, equations, workspace limits and troubleshooting.

## Use the Python API

Run this example from the repository root. The validation file uses the default bounds.

```python
import json
from pathlib import Path

from scara_arm_calibration import (
    Arm,
    Observation,
    evaluate_calibration,
    predict_position,
    solve_calibration,
)

data = json.loads(Path("examples/validation.json").read_text(encoding="utf-8"))
nominal = Arm(**data["nominal_arm"])

def pairs(key):
    return [
        Observation(target=tuple(p["target"]), measured=tuple(p["measured"]))
        for p in data[key]
    ]

fit = solve_calibration(nominal, pairs("observations"))
if not fit.converged:
    raise RuntimeError("Check the point layout and bounds")

score = evaluate_calibration(nominal, fit.arm, pairs("validation"))
print(f"Held-out RMS error {score.final_rmse:.4f} mm")
print(predict_position((120, 200), nominal, fit.arm))
```

For accepted fields, result types and exit codes, see the [reference](docs/reference.md) and [JSON Schema](examples/input.schema.json).

## When does a six-parameter fit help?

In a simulation with changes to the links, joint references and base, the full fit gave the lowest held-out RMS error. With a pure base shift, a constant XY offset did slightly better.

| Simulated change | Uncorrected | XY offset | Six parameters |
| --- | ---: | ---: | ---: |
| Links, angles and base | 1.7592 mm | 0.9886 mm | **0.0759 mm** |
| Base only | 0.5029 mm | **0.0734 mm** | 0.0758 mm |

Run `python3 scripts/benchmark.py` to reproduce these results across 20 trials per case. The [validation guide](docs/validation.md) explains the noise model, baselines and how to test a real dataset. These simulations do not verify the hardware results reported in the original case study.

## Contributing and citation

Run `python3 -m unittest discover -s tests -v`. See the [contributing guide](CONTRIBUTING.md) for development checks and the [changelog](CHANGELOG.md) for migration notes.

If you use the solver in research, cite the software and include the commit you tested. See [CITATION.cff](CITATION.cff) for machine-readable citation details.

> [Lucas Marques](https://lucasgmarques.com/). *[SCARA Arm Calibration](https://github.com/lucasmkrx/scara-arm-calibration)* [Computer software]. GitHub.

Licensed under the [MIT license](LICENSE).
