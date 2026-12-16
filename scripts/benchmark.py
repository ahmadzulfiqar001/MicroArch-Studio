"""Run reproducible experiments: python -m scripts.benchmark."""

import csv
import json
from pathlib import Path

from backend.engine.analysis import compare
from backend.engine.workloads import WORKLOADS


def main():
    results = []
    for name, workload in WORKLOADS.items():
        for row in compare(workload["source"], workload.get("memory")):
            results.append({"workload": name, **row})
    destination = Path(__file__).resolve().parents[1] / "experiments" / "results"
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "benchmarks.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    with (destination / "benchmarks.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["workload", "mode", "width", "cycles", "retired", "ipc", "speedup", "average_rob", "validation"])
        for row in results:
            writer.writerow([row["workload"], row["config"]["mode"], row["config"]["width"], row["metrics"]["cycles"], row["metrics"]["retired"], row["metrics"]["ipc"], row["speedup"], row["metrics"]["average_rob"], row["validation"]])
    assert all(row["validation"] == "passed" for row in results)
    print(f"Saved {len(results)} validated experiments to {destination}")


if __name__ == "__main__": main()
