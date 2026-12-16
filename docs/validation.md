# How accurate is SCARA arm calibration?

For simulated changes in link lengths, joint references and base position, this solver reduced held-out RMS position error from **1.7592 mm to 0.0759 mm** across 20 trials. An XY offset alone reached 0.9886 mm. The simulation follows the solver’s two-link model.

[Lucas Marques](https://lucasgmarques.com/) reports the original AMBOTS hardware results in his [SCARA arm calibration case study](https://lucasgmarques.com/projects/scara). The benchmark below tests the current software on synthetic data and cannot independently verify those hardware results.

## Reproduce the benchmark

From the repository root, run the [benchmark script](../scripts/benchmark.py) with Python 3.10 or newer. No external packages or downloads are needed.

```bash
python3 scripts/benchmark.py
```

| Simulated change | Uncorrected | XY offset | Six parameters |
| --- | ---: | ---: | ---: |
| Links, angles and base | 1.7592 mm | 0.9886 mm | **0.0759 mm** |
| Base only | 0.5029 mm | **0.0734 mm** | 0.0758 mm |

Each entry is the root mean square of Euclidean errors on the **same held-out poses** for that case. Smaller values indicate closer agreement with targets. For a pure base shift, two translation parameters are sufficient. Additional freedom can fit noise, which helps explain why the simpler offset scored slightly better in that case.

### How were the data generated?

- The nominal arm has two 220 mm links, references of −49° and 166°, and a base at (150, −50) mm.
- In the geometry case the links change by (+0.7, −0.7) mm, the references by (+0.5°, −0.4°) and the base by (+0.4, +0.3) mm. In the second case only the base moves.
- The script computes nominal endpoints from known angles using forward kinematics independent of the solver. It adds independent, zero-mean Gaussian noise with a standard deviation of 0.05 mm to each measured coordinate. Targets are exact endpoints for the changed geometry at the same joint offsets.
- Each trial uses 16 fitting poses and 36 different test poses inside the training angle range. The 20 trials repeat these grids with fresh noise. The random seed resets to 0 for each case so the two cases share the same noise sequence.
- The offset baseline adds the mean `target − measured` vector from the fitting set. The full solver uses its default bounds. No test target affects either fit. Each reported RMS pools 720 predictions at 36 unique test poses.

This tests **interpolation** under a specific noise model. It cannot establish accuracy outside the tested region, verify mechanical repeatability or rank all calibration algorithms. The comparison covers uncorrected XY and a constant offset.

### Why does the CLI example give a different number?

The [validation file](../examples/validation.json) contains just the first geometry trial, rounded to 0.001 mm. Run it to inspect each prediction through the residuals.

```bash
python3 -m scara_arm_calibration --input examples/validation.json --json
```

For those 36 validation poses, RMS falls from **1.7672 to 0.0749 mm** and maximum error from **2.2644 to 0.1507 mm**. The 16 fitting pairs and the validation pairs appear in different arrays. The [reference](reference.md) describes the report fields.

## What does the original four-point example show?

The [original demonstration](../examples/sample.json) fits the same four positions that it scores. It reduces fitting RMS from **1.1236 to 0.0137 mm**, with maximum error decreasing from **1.5811 to 0.0177 mm**. It provides no independent estimate of accuracy.

![Before and after Euclidean errors on the four fitting points, logarithmic scale](figures/02-position-errors.svg)

The largest drop happens in the first accepted step. The final two updates refine the same fit. The solver checks convergence on a fourth iteration.

![Four-point RMS fitting error from the nominal geometry through three accepted updates](figures/03-convergence.svg)

## How do I validate a calibration on real measurements?

1. **Choose a tolerance and test set first.** Hold out complete poses across your intended working area. Keep readings from one command together. If you tune the model on those results, reserve fresh positions for the final check.
2. **Record both sets in one file.** Follow the [measurement guide](guide.md). Put fitting pairs in `observations` and untouched pairs in `validation`. Use identical units and coordinate conventions.
3. **Compare errors on identical poses.** Run the CLI with `--json`. Inspect `validation.final_rmse` and `validation.final_max_error` alongside their initial values. Check whether a constant XY offset suffices.
4. **Inspect the residuals.** A small average can hide a large error near a boundary. Group residuals by workspace region and approach direction. Repeat measurements to estimate the noise floor.
5. **Report the conditions.** Include the arm, tool, load, measurement method and uncertainty, point layout, branch, bounds, software revision, convergence and both RMS and maximum errors. Distinguish model predictions from physical measurements after applying a correction.

A failed tolerance check matters even if the solver converges. If errors depend on direction, load or time, investigate effects outside this rigid planar model before fitting more parameters.
