"""Create a descriptive cost/coverage table from paper or completed-run aggregates."""
import argparse
import csv
import sys
from decimal import Decimal
from pathlib import Path

REFERENCE = Path(__file__).resolve().parent / "references" / "gungnir_icnp2025"
PAPER_ROOTS = 227894
ROUND_SIZE = 16
LOCAL = ["run_id", "protocol", "method", "root_count", "Bprefix",
         "actual_packets", "CovRouting", "CovAS", "CovSpace", "net_addresses"]
OUTPUT = ["source", "id", "protocol", "method", "root_count", "Bprefix",
          "BTotal", "nominal_packets", "actual_packets", "packet_equivalents_16",
          "CovRouting", "CovAS", "CovSpace", "net_addresses", "routing_pct",
          "units_per_root", "cost_basis"]


def paper_row(row):
    units = int(row["BTotal"])
    return dict(row, source="ICNP2025", id=row["table"], root_count=PAPER_ROOTS,
                nominal_packets=ROUND_SIZE * units, cost_basis="paper_units",
                units_per_root=f"{Decimal(units) / PAPER_ROOTS:.6f}",
                routing_pct=f"{100 * Decimal(row['CovRouting']) / PAPER_ROOTS:.6f}")


def local_row(row):
    roots, sent = int(row["root_count"]), int(row["actual_packets"])
    covered = int(row["CovRouting"])
    if roots <= 0 or sent < 0 or not 0 <= covered <= roots:
        raise ValueError("invalid root or packet counts")
    if row["net_addresses"] and not 0 <= int(row["net_addresses"]) <= int(row["CovSpace"]):
        raise ValueError("net_addresses must be between zero and the address union")
    return dict(row, id=row["run_id"], source="local", root_count=roots,
                cost_basis="actual_packets", packet_equivalents_16=Decimal(sent) / ROUND_SIZE,
                routing_pct=f"{100 * Decimal(covered) / roots:.6f}")


def write_report(stream, local=None):
    writer = csv.DictWriter(stream, OUTPUT, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    with (REFERENCE / "tables.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            writer.writerow(paper_row(row))
    if local:
        with local.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if set(reader.fieldnames or []) != set(LOCAL):
                raise ValueError("use the columns from local_runs_template.csv")
            for row in reader:
                writer.writerow(local_row(row))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, help="completed-run CSV, one aggregate per row")
    parser.add_argument("--output", type=Path, help="new CSV file, default stdout")
    args = parser.parse_args()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("w", newline="", encoding="utf-8") as output:
            write_report(output, args.runs)
    else:
        write_report(sys.stdout, args.runs)
