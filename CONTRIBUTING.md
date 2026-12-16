# Contributing to SCARA Arm Calibration

Keep the solver and CLI usable with the Python standard library. Run commands from the repository root with Python 3.10 or newer. The development tools are optional for library users.

## Development checks

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e . -r requirements-dev.txt
python -m unittest discover -s tests -v
ruff check .
mypy scara_arm_calibration
python scripts/generate_figures.py
python scripts/benchmark.py
```

On Windows, activate the virtual environment with `.venv\Scripts\Activate.ps1` in PowerShell. Without the development packages, the standard-library tests still run. Only the checks that need the JSON Schema validator are skipped.

- For solver changes, test both successful fits and failure modes. Generate synthetic targets independently of the inverse kinematics under test. Check convergence, constraints and error on separate positions.
- When changing input fields, update the [schema](examples/input.schema.json), [reference](docs/reference.md), examples and CLI tests together. Preserve the default JSON output for existing callers.
- If results change, explain why. Recompute the tables in the [README](README.md) and [validation guide](docs/validation.md). Commit regenerated figures with their source.
- To report a bug, include the smallest reproducible input you can share, Python version, command, exit status and expected outcome. Remove private machine identifiers and sensitive measurements.

## Documentation

Write the [README](README.md) and [guides](docs/guide.md) in GitHub Markdown. Keep examples runnable from the repository root and use relative links to files and figures. When reporting accuracy, distinguish fitting errors, held-out predictions and physical measurements. Link to [Lucas Marques’s case study](https://lucasgmarques.com/projects/scara) for the original hardware project.
