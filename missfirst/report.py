import csv
import json


def save(output, rows):
    output.mkdir(exist_ok=True, parents=True)
    (output/"summary.json").write_text(
        json.dumps(rows,indent=2,allow_nan=False)+"\n", encoding="utf-8")
    fields = [k for k in rows[0] if k != "first_zero_counts"]
    with (output/"summary.csv").open("w",newline="",encoding="utf-8") as f:
        writer = csv.DictWriter(f,fieldnames=fields,extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return sum((output/name).stat().st_size for name in ("summary.json","summary.csv"))
