"""Compute the karma stability results directly from ten raw CSV snapshots.

Usage: python compute_late_stability.py PATH_TO_SNAPSHOT_DIRECTORY

Requires NumPy, ReportLab, pypdfium2 and Pillow. Each export_<infix>_<iteration>.csv
is headerless, with one run per row and one user balance per column. Rows
identify the same runs across files. The average per-run SD figure (PNG and
SVG) is saved alongside the results JSON.
"""

import argparse
import csv
import hashlib
import io
import json
import math
from contextlib import closing
from pathlib import Path

import numpy as np


# The checkpoint numbers match the iteration numbers in the CSV filenames.
CHECKPOINTS = tuple(range(1000, 10001, 1000))
INITIAL_KARMA = 42
BOOTSTRAP_SAMPLES = 20_000
# A fixed seed makes the bootstrap intervals reproducible.
BOOTSTRAP_SEED = 20261026
DEFAULT_OUTPUT = (
    Path(__file__).resolve().parent
    / "late_stability"
    / "standalone"
    / "late_stability_results.json"
)
DEFAULT_DATA_DIR = Path.home() / "Downloads" / "parking-simulation-data"
DEFAULT_REFERENCE = 2000
DEFAULT_TOLERANCE = 0.05


def add_path_arguments(parser):
    """Give all analysis and plotting commands the same file arguments."""
    parser.add_argument("data_dir", nargs="?", type=Path,
                        help="Directory containing the raw export CSVs.")
    parser.add_argument("--data-dir", dest="data_dir_option", type=Path,
                        help=f"Alternate spelling for the CSV directory (default: {DEFAULT_DATA_DIR}).")
    parser.add_argument("--output-dir", type=Path,
                        help=f"Directory for generated files (default: {DEFAULT_OUTPUT.parent}).")
    parser.add_argument("--results", "--output", type=Path,
                        help="Results JSON path. By default it is late_stability_results.json in the output directory.")
    parser.add_argument("--infix", type=str, default="",
                        help="Optional infix to add to the CSV names.")


def resolve_paths(parser, args):
    if args.data_dir is not None and args.data_dir_option is not None:
        parser.error("Give the CSV directory either positionally or via --data-dir.")
    data_dir = args.data_dir or args.data_dir_option or DEFAULT_DATA_DIR
    output_dir = args.output_dir
    if output_dir is None:
        output_dir = args.results.parent if args.results else DEFAULT_OUTPUT.parent
    results_path = args.results or output_dir / DEFAULT_OUTPUT.name
    return data_dir, results_path, output_dir


def read_snapshot(path):
    """Return the balances and SHA-256 of the exact CSV bytes read."""
    raw = path.read_bytes()
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
    if not rows or not rows[0] or any(len(row) != len(rows[0]) for row in rows):
        raise ValueError(f"{path.name} must contain a nonempty rectangular matrix.")
    try:
        balances = np.array(rows, dtype=float)
    except ValueError as error:
        raise ValueError(f"{path.name} contains a nonnumeric balance.") from error
    if not np.isfinite(balances).all():
        raise ValueError(f"{path.name} contains a nonfinite balance.")
    return balances, hashlib.sha256(raw).hexdigest()


def read_snapshots(data_dir, csv_prefix="export"):
    """Load the ten aligned matrices and record which CSV bytes were used."""
    sources = [data_dir / f"{csv_prefix}_{iteration}.csv" for iteration in CHECKPOINTS]
    snapshots, digests = zip(*(read_snapshot(source) for source in sources))
    shape = snapshots[0].shape
    # The files must contain the same number of runs and users. The pairing
    # assumes that the run order is the same in each export.
    for source, balances in zip(sources, snapshots):
        if balances.shape != shape:
            raise ValueError(f"{source.name} has shape {balances.shape}; expected {shape}.")
    hashes = {source.name: digest for source, digest in zip(sources, digests)}
    return snapshots, hashes


def calculate_results(snapshots, hashes, reference, tolerance, csv_prefix="export"):
    num_runs, users_per_run = snapshots[0].shape
    # axis=1 takes the SD across users in each row. ddof=0 divides the sum of
    # squared deviations by the number of users in the run.
    # Stack those SDs in a matrix with one row per run and one column per checkpoint.
    run_sds = np.column_stack([balances.std(axis=1, ddof=0) for balances in snapshots])
    # Average down each checkpoint column to give every run equal weight.
    mean_sds = run_sds.mean(axis=0)

    # Each bootstrap replicate draws num_runs whole runs with replacement.
    # A multinomial weight counts how many times a run was drawn. Applying
    # the same weights at all checkpoints preserves the pairing across time.
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    run_probabilities = np.full(num_runs, 1 / num_runs)
    weights = rng.multinomial(num_runs, run_probabilities, size=BOOTSTRAP_SAMPLES)
    bootstrap_means = (weights / num_runs) @ run_sds
    # Take the central 95% of the resampled means separately at each checkpoint.
    lower, upper = np.quantile(bootstrap_means, [0.025, 0.975], axis=0)

    # Use the chosen checkpoint as the denominator for all subsequent changes.
    # The dispersion check passes only if every observed deviation is within
    # tolerance. A zero reference SD leaves this relative comparison undefined.
    reference_index = CHECKPOINTS.index(reference)
    reference_sd = float(mean_sds[reference_index])
    max_deviation = None
    stabilized = None
    if reference_sd > 0:
        relative_deviations = np.abs(mean_sds[reference_index:] - reference_sd) / reference_sd
        max_deviation = float(relative_deviations.max())
        stabilized = max_deviation <= tolerance

    checkpoints = []
    maximum = max(float(balances.max()) for balances in snapshots)
    maximum_locations = []
    for index, (iteration, balances) in enumerate(zip(CHECKPOINTS, snapshots)):
        # These quantiles summarize all user balances at this checkpoint.
        q25, q75, p95, p99 = np.quantile(balances, [0.25, 0.75, 0.95, 0.99])
        # Only the reference checkpoint and later observations enter the check.
        deviation = None
        if index >= reference_index and reference_sd > 0:
            deviation = float(abs(mean_sds[index] - reference_sd) / reference_sd)
        checkpoints.append({
            "iteration": iteration,
            "source_file": f"{csv_prefix}_{iteration}.csv",
            "mean_balance": float(balances.mean()),
            "median_balance": float(np.median(balances)),
            "minimum_balance": float(balances.min()),
            "maximum_balance": float(balances.max()),
            "q25": float(q25),
            "q75": float(q75),
            "p95": float(p95),
            "p99": float(p99),
            "count_above_2_5_times_initial": int(np.count_nonzero(balances > 2.5 * INITIAL_KARMA)),
            "pooled_population_sd": float(balances.std(ddof=0)),
            "mean_per_run_sd": float(mean_sds[index]),
            "mean_per_run_sd_ci95": [float(lower[index]), float(upper[index])],
            "across_run_sd_of_run_sds": float(run_sds[:, index].std(ddof=1)) if num_runs > 1 else None,
            "relative_deviation_from_reference": deviation,
        })
        if balances.max() == maximum:
            # Record every tie using CSV row and column numbers starting at 1.
            for row, column in np.argwhere(balances == maximum):
                maximum_locations.append({
                    "iteration": iteration,
                    "source_file": f"{csv_prefix}_{iteration}.csv",
                    "run_1based": int(row) + 1,
                    "user_column_1based": int(column) + 1,
                })

    def paired_change(start, end):
        # Subtract within each replicate so both means use the same set of runs.
        differences = bootstrap_means[:, end] - bootstrap_means[:, start]
        change = float(mean_sds[end] - mean_sds[start])
        return change, np.quantile(differences, [0.025, 0.975]).tolist()

    paired_changes = []
    for index in range(reference_index + 1, len(CHECKPOINTS)):
        change, interval = paired_change(reference_index, index)
        paired_changes.append({"iteration": CHECKPOINTS[index],
                               "change_in_mean_per_run_sd": change, "paired_ci95": interval})

    contrasts = []
    for start, end in ((0, 1), (1, len(CHECKPOINTS) - 1)):
        change, interval = paired_change(start, end)
        contrasts.append({"iteration_a": CHECKPOINTS[start], "iteration_b": CHECKPOINTS[end],
                          "mean_sd_change": change, "bootstrap95": interval})

    return {
        "times": [record["iteration"] for record in checkpoints],
        "raw_hashes": hashes,
        # Compatibility fields used by plot_average_per_run_sd.py. Derive them
        # from the same records as the standalone plot so the values agree.
        "snapshot_stats": [
            {
                "iterations": record["iteration"],
                "sd_population": record["pooled_population_sd"],
                "mean_within_run_sd": record["mean_per_run_sd"],
            }
            for record in checkpoints
        ],
        "initial_karma": INITIAL_KARMA,
        "runs": num_runs,
        "users_per_run": users_per_run,
        "balances_checked": len(snapshots) * num_runs * users_per_run,
        "within_run_sd_ddof": 0,
        "bootstrap": {"samples": BOOTSTRAP_SAMPLES, "seed": BOOTSTRAP_SEED, "unit": "aligned run"},
        "stability": {
            "reference_checkpoint": reference,
            "last_checkpoint": CHECKPOINTS[-1],
            "reference_mean_per_run_sd": reference_sd,
            "relative_tolerance": tolerance,
            "maximum_relative_deviation": max_deviation,
            "within_tolerance": stabilized,
        },
        "maximum_karma": maximum,
        "maximum_over_initial_karma": maximum / INITIAL_KARMA,
        "maximum_locations": maximum_locations,
        "checkpoints": checkpoints,
        "paired_changes_from_reference": paired_changes,
        "paired_sd_contrasts": contrasts,
    }


def load_plot_inputs(parser, args, output_names, csv_prefix="export"):
    """Load matching results and run the current analysis for older JSON files."""
    data_dir, results_path, output_dir = resolve_paths(parser, args)
    try:
        source_paths = {(data_dir / f"{csv_prefix}_{iteration}.csv").resolve() for iteration in CHECKPOINTS}
        protected_paths = source_paths | {results_path.resolve()}
        if any((output_dir / name).resolve() in protected_paths for name in output_names):
            raise ValueError("Figure outputs must be distinct from the input JSON and CSVs.")
        results = json.loads(results_path.read_text(encoding="utf-8"))
        if results["times"] != list(CHECKPOINTS):
            raise ValueError(f"{results_path.name} has a different checkpoint list.")
        snapshots, hashes = read_snapshots(data_dir, csv_prefix)
        for name, digest in hashes.items():
            if results["raw_hashes"].get(name) != digest:
                raise ValueError(f"{name} differs from the CSV used to produce {results_path}.")

        # Older results predate the full per-run SD records. Recalculate them
        # from the verified raw data so every figure uses the same statistic.
        checkpoints = results.get("checkpoints")
        if checkpoints is None or "paired_sd_contrasts" not in results:
            settings = results.get("stability", {})
            results = calculate_results(snapshots, hashes,
                                        settings.get("reference_checkpoint", DEFAULT_REFERENCE),
                                        settings.get("relative_tolerance", DEFAULT_TOLERANCE),
                                        csv_prefix)
        elif [record["iteration"] for record in checkpoints] != results["times"]:
            raise ValueError(f"{results_path.name} has inconsistent checkpoint records.")
        output_dir.mkdir(parents=True, exist_ok=True)
    except FileNotFoundError as error:
        parser.exit(1, f"{error}\nRun compute_late_stability.py to generate the results JSON.\n")
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"Could not load {results_path} and its CSVs: {error}\n")
    return results, snapshots, output_dir


def save_figure(drawing, png_path, svg_path):
    """Write the same plot as a PNG and an SVG."""
    import pypdfium2
    from reportlab.graphics import renderPDF, renderSVG

    # Use PDF only as an in-memory rendering step for the PNG.
    with pypdfium2.PdfDocument(renderPDF.drawToString(drawing)) as pdf:
        with closing(pdf[0]) as page, closing(page.render(scale=2.5)) as bitmap:
            bitmap.to_pil().save(png_path)
    renderSVG.drawToFile(drawing, str(svg_path))


def save_average_sd_plot(results, png_path, svg_path):
    """Plot the mean per-run SD and its pointwise bootstrap intervals."""
    from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, Rect, String
    from reportlab.lib.colors import HexColor, white

    records = results["checkpoints"]
    drawing = Drawing(900, 525)
    drawing.add(Rect(0, 0, 900, 525, fillColor=white, strokeColor=None))
    ink = HexColor("#1b2a3a")
    muted = HexColor("#526475")
    grid = HexColor("#dce3e9")
    blue = HexColor("#356d9d")

    def label(x, y, text, size=11, color=muted, anchor="start", bold=False):
        font = "Helvetica-Bold" if bold else "Helvetica"
        drawing.add(String(x, y, text, fontName=font, fontSize=size,
                           fillColor=color, textAnchor=anchor))

    def line(x1, y1, x2, y2, color, width=0.8):
        drawing.add(Line(x1, y1, x2, y2, strokeColor=color, strokeWidth=width))

    left, bottom, width, height = 78, 138, 773, 269
    first, last = records[0]["iteration"], records[-1]["iteration"]
    x_pad = (last - first) * 0.035
    lowest = min(record["mean_per_run_sd_ci95"][0] for record in records)
    highest = max(record["mean_per_run_sd_ci95"][1] for record in records)
    tick = max(1, math.ceil((highest - lowest) / 4))
    ymin = max(0, math.floor((lowest - tick / 4) / tick) * tick)
    ymax = math.ceil((highest + tick / 4) / tick) * tick

    # Map iteration and SD values to drawing coordinates, allowing room for all whiskers.
    def plot_x(iteration):
        return left + (iteration - first + x_pad) / (last - first + 2 * x_pad) * width

    def plot_y(sd):
        return bottom + (sd - ymin) / (ymax - ymin) * height

    label(35, 489, "Average per-run standard deviation", 24, ink, bold=True)
    label(35, 463, f"SD of {results['users_per_run']} user balances within each run, "
          f"averaged across {results['runs']} runs.", 12)
    label(left, bottom + height + 15, "Mean within-run SD (karma)")
    for value in range(ymin, ymax + 1, tick):
        y = plot_y(value)
        line(left, y, left + width, y, grid)
        label(left - 10, y - 4, str(value), anchor="end")
    line(left, bottom, left + width, bottom, ink)
    line(left, bottom, left, bottom + height, ink)
    for record in records:
        iteration = record["iteration"]
        x = plot_x(iteration)
        line(x, bottom, x, bottom - 4, ink)
        label(x, bottom - 21, f"{iteration:,}", anchor="middle")
    label(left + width / 2, bottom - 47, "Iterations", 12, anchor="middle")

    # The reference marker follows --reference rather than a fixed iteration.
    reference = results["stability"]["reference_checkpoint"]
    x_reference = plot_x(reference)
    drawing.add(PolyLine([x_reference, bottom, x_reference, bottom + height],
                         strokeColor=HexColor("#a8afb8"), strokeWidth=1,
                         strokeDashArray=[4, 4], fillColor=None))
    label(left + width, bottom + height + 15, f"Reference at {reference:,} iterations", anchor="end")

    points = []
    for record in records:
        x = plot_x(record["iteration"])
        lower, upper = (plot_y(value) for value in record["mean_per_run_sd_ci95"])
        line(x, lower, x, upper, blue, 1.2)
        for y in (lower, upper):
            line(x - 5, y, x + 5, y, blue, 1.2)
        points.extend([x, plot_y(record["mean_per_run_sd"])])
    drawing.add(PolyLine(points, strokeColor=blue, strokeWidth=1.8, fillColor=None))
    for x, y in zip(points[::2], points[1::2]):
        drawing.add(Circle(x, y, 3.8, fillColor=blue, strokeColor=None))
    label(35, 54, "Whiskers show pointwise 95% bootstrap confidence intervals for the mean across runs.")
    label(35, 32, "Each run contributes equally. Bootstrap resampling keeps the same runs aligned across checkpoints.", 10)

    save_figure(drawing, png_path, svg_path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_path_arguments(parser)
    parser.add_argument("--reference", type=int, choices=CHECKPOINTS[:-1], default=DEFAULT_REFERENCE,
                        help="Reference checkpoint for the stability check (default: 2000).")
    parser.add_argument("--tolerance", type=float, default=DEFAULT_TOLERANCE,
                        help="Relative tolerance as a fraction (default: 0.05 for 5%%).")
    args = parser.parse_args()
    if not np.isfinite(args.tolerance) or args.tolerance < 0:
        parser.error("--tolerance must be finite and nonnegative.")

    data_dir, results_path, output_dir = resolve_paths(parser, args)
    png_path = output_dir / "average_per_run_sd.png"
    svg_path = output_dir / "average_per_run_sd.svg"
    csv_prefix = f"export{args.infix}"
    try:
        destinations = {path.resolve() for path in (results_path, png_path, svg_path)}
        sources = {(data_dir / f"{csv_prefix}_{iteration}.csv").resolve() for iteration in CHECKPOINTS}
        if len(destinations) != 3 or destinations.intersection(sources):
            raise ValueError("The JSON and figure paths must be distinct from one another and the input CSVs.")
        snapshots, hashes = read_snapshots(data_dir, csv_prefix)
        results = calculate_results(snapshots, hashes, args.reference, args.tolerance, csv_prefix)
        output_dir.mkdir(parents=True, exist_ok=True)
        results_path.parent.mkdir(parents=True, exist_ok=True)
        save_average_sd_plot(results, png_path, svg_path)
        results_path.write_text(json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    except ImportError as error:
        parser.exit(1, f"{error}. The figure requires ReportLab, pypdfium2 and Pillow.\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")

    print(f"{'Iterations':>10}  {'Mean run SD':>12}  {'95% bootstrap interval':>24}")
    for record in results["checkpoints"]:
        lo, hi = record["mean_per_run_sd_ci95"]
        print(f"{record['iteration']:10,d}  {record['mean_per_run_sd']:12.2f}  [{lo:6.2f}, {hi:6.2f}]")
    stability = results["stability"]
    deviation = stability["maximum_relative_deviation"]
    if deviation is None:
        print("The relative stability check is undefined because the reference SD is zero.")
    else:
        verdict = "within tolerance" if stability["within_tolerance"] else "outside tolerance"
        print(f"From {args.reference:,} to {CHECKPOINTS[-1]:,}, the largest deviation from the reference "
              f"is {deviation:.2%} ({verdict} of {args.tolerance:.2%}).")
    print(f"Maximum karma: {results['maximum_karma']:g}")
    print(f"Results written to {results_path.resolve()}")
    print(f"Average per-run SD plot written to {png_path.resolve()} and {svg_path.resolve()}")


if __name__ == "__main__":
    main()
