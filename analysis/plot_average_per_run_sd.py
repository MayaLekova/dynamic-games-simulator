"""Render the average per-run SD from the shared stability results."""

import argparse
import csv
import json

from compute_late_stability import add_path_arguments, load_plot_inputs, save_average_sd_plot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_path_arguments(parser)
    csv_prefix = f"export{parser.args.infix}"

    results, _, output_dir = load_plot_inputs(parser, parser.parse_args(), (
        "average_per_run_sd.png", "average_per_run_sd.svg",
        "average_per_run_sd.csv", "average_per_run_sd_results.json",
    ), csv_prefix)

    # Keep the per-figure CSV and JSON formats used by earlier runs.
    records = []
    for checkpoint in results["checkpoints"]:
        lower, upper = checkpoint["mean_per_run_sd_ci95"]
        records.append({
            "iterations": checkpoint["iteration"],
            "mean_per_run_sd": checkpoint["mean_per_run_sd"],
            "ci95_lower": lower,
            "ci95_upper": upper,
            "pooled_sd": checkpoint["pooled_population_sd"],
            "across_run_sd_of_run_sds": checkpoint["across_run_sd_of_run_sds"],
        })
    metadata = {
        "method": "Compute population SD within each run, then average equally across runs.",
        "n_runs": results["runs"],
        "users_per_run": results["users_per_run"],
        "bootstrap_replicates": results["bootstrap"]["samples"],
        "bootstrap_seed": results["bootstrap"]["seed"],
        "interval_method": "Pointwise 95% percentile intervals from resampling aligned whole runs.",
        "checkpoints": records,
        "paired_contrasts": results["paired_sd_contrasts"],
        "source_hashes": results["raw_hashes"],
    }

    save_average_sd_plot(results, output_dir / "average_per_run_sd.png",
                         output_dir / "average_per_run_sd.svg")
    with (output_dir / "average_per_run_sd.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    (output_dir / "average_per_run_sd_results.json").write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    print(f"Saved average per-run SD figure and data to {output_dir.resolve()}")


if __name__ == "__main__":
    main()
