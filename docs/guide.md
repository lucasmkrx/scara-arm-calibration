# How to calibrate a two-link SCARA arm

Start with your nominal arm geometry and XY pairs for the same commands. Fit on positions spread across the workspace, then measure the prediction error at separate positions. Use this approach for a planar arm with two revolute joints operating on one positive elbow-angle branch.

## What should I measure?

Choose a fixed coordinate system. Keep the origin, X and Y directions, length unit, tool point and operating conditions consistent. A point in camera pixels and a target in machine millimeters need a common frame before fitting.

For a command intended to reach (50, 50) mm, suppose the endpoint lands at (50.4, 49.2) mm. Record one pair as follows.

```json
{"target": [50, 50], "measured": [50.4, 49.2]}
```

Here the raw error is (+0.4, −0.8) mm, or 0.8944 mm in Euclidean distance. The algorithm maps the **measured** point toward its **target**. Reversing the fields changes the problem.

If your input is a log of encoder angles and independently measured physical endpoints, you already know the joint angles. This solver instead infers them from XY. For physical link identification from that log, fit a forward model to the recorded angles directly.

## How many calibration points do I need?

The solver requires **at least four distinct measured points**. Four points give eight scalar coordinates for six unknowns. Even many points can leave the geometry ambiguous.

- Vary both the direction and the distance from the base. On one circle centered at the base, every point has the same elbow angle. The two links then rotate together, so their contributions cannot be separated.
- Cover the region where you need accuracy. Include interior positions as well as points near its edges. Avoid fully extended or folded poses where small XY errors can cause large angle changes.
- Reserve additional commands for validation before choosing the bounds. Keep repeated measurements of a single command in one group. Small differences from noise can conceal duplicates.
- If you take several readings at each pose, record the spread to quantify repeatability. A mean position per command can prevent frequently sampled poses from dominating the fit.

## Which points are reachable?

Let `r` be the distance from a measured point to the nominal base and `Lp` and `Ld` the two nominal link lengths. Every measured point must satisfy this strict inequality.

```text
r = hypot(measured_x − base_x, measured_y − base_y)
|Lp − Ld| < r < Lp + Ld
```

For two 220 mm links with a base at (150, −50) mm, the required radius lies strictly between 0 and 440 mm. The base itself and the outer circle are excluded. This check applies to measured points in both sets. It describes mathematical reach and does not check mechanical joint limits.

## How does the calibration algorithm work?

![Base, shoulder angle measured from positive X, relative elbow angle, proximal and distal links, and tip position](figures/01-kinematic-model.svg)

The proximal joint rotates from positive X toward positive Y. The distal angle is **relative to the proximal link**. The two angles stored on an `Arm` are reference angles. Each pose adds its own joint offsets to those references.

**1. Infer the nominal pose.** Subtract the nominal base from the measurement to get `dx` and `dy`. The cosine law gives the following inverse kinematics. The implementation uses equivalent half-angle expressions to retain precision near a folded arm.

```text
qd = acos((r² − Lp² − Ld²) / (2 Lp Ld))
qp = atan2(dy, dx) − atan2(Ld sin(qd), Lp + Ld cos(qd))
```

The positive solution has `0° < qd < 180°`. XY alone cannot distinguish the two possible elbow configurations. A dataset from the other branch or one mixing both branches requires a different model.

**2. Keep the joint offsets fixed.** For each pose, subtract the nominal reference angles from `qp` and `qd`. Add these offsets to each candidate arm’s reference angles to obtain `θp` and `θd`. The API uses degrees. The implementation converts angles to radians for trigonometric functions.

**3. Predict the endpoint.** For candidate lengths and base coordinates, the planar forward kinematics are

```text
x = bx + Lp cos(θp) + Ld cos(θp + θd)
y = by + Lp sin(θp) + Ld sin(θp + θd)
```

**4. Fit all six parameters together.** The solver minimizes the sum of squared X and Y residuals over the fitting pairs. It uses an analytic Jacobian, checks that the nominal layout identifies six independent directions and scales the Jacobian columns before solving a damped least-squares step. At a bound it can hold one parameter fixed while improving the others. Only steps that reduce RMS error enter the history.

The solver starts at the nominal arm. The bounds restrict each change from that starting point. Convergence indicates a local stopping condition within those bounds. It does not establish a unique global solution.

## How do I choose the bounds?

Set `length` and `base` to plausible maximum deviations in the coordinate unit and `angle` in degrees. For example, if the lengths are known within 2 mm, the joint references within 1° and the base within 3 mm per axis, use the following object as `parameter_ranges`.

```json
{"length": 2, "angle": 1, "base": 3}
```

When converting millimeters to meters, divide coordinates, lengths, base positions and **both distance bounds** by 1,000. Keep the angles and their bounds unchanged. The `unit` field only labels the output.

## What if calibration fails or makes predictions worse?

| Symptom | What to check |
| --- | --- |
| Outside the reachable workspace | Check the base origin, units and link lengths. Compute the radius of the reported measurement. |
| Cannot identify all six parameters | Add points at different radii and directions. Check for poses with a fixed joint or fixed distal link direction. |
| Fit lands on a bound | Review measurement precision, the frame and the physical basis for the allowed change. |
| `converged` is false | Inspect the history, point spread and constraints. The last accepted fit is available for diagnosis. |
| Low fitting error but high validation error | Check group separation, elbow branch, coverage, outliers and direction-dependent errors. Compare with a simple offset. |

The fitted parameters describe a correction in this model. They can absorb errors in measurement, origin or reference angles. Do not assume they are direct measurements of the robot or values ready to write to a controller. Verify the results with the [validation procedure](validation.md) and consult the [CLI and API reference](reference.md) for field definitions.
