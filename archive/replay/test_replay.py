import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from missfirst.config import Config, PROJECT
from missfirst.controller import analyze, execute
from missfirst.dataset import read_export
from missfirst.statistics import brier, paired_costs, retests

DEMO = PROJECT/"examples"/"demo.json"


class ReplayTests(unittest.TestCase):
    def test_inclusive_cutoff_and_union(self):
        result = analyze(read_export(DEMO))
        self.assertEqual(result["checkpoints"][0]["net_addresses"], 2**78)
        a, b = result["endpoints"]
        self.assertEqual(a["raw_sum"], 2**80 + 2**79)
        self.assertEqual(a["net_addresses"], 3*2**78)
        self.assertEqual((b["distinct"], b["events"]), (1, 2))
        self.assertEqual(result["overlap"][0]["shared"], 2**79)

    def test_preserve_discrepancy(self):
        d = read_export(DEMO)
        d["budget_checkpoints"][0]["new_ipv6_addresses"] = str(2**79)
        r = analyze(d)["checkpoints"][0]
        self.assertEqual(r["differing_fields"], "new_ipv6_addresses")
        self.assertEqual(r["recorded_new_addresses"], str(r["raw_sum"]))

    def test_history_separation(self):
        d = read_export(DEMO)
        d["historical_frp_snapshots"].append(dict(snapshot_id="other",protocol="demo",entries=[]))
        d["run_configs"][1]["historical_snapshot_id"] = "other"
        self.assertEqual(analyze(d)["overlap"], [])

    def test_unobserved_is_not_a_failure(self):
        sample = dict(calibration_id="c",protocol="demo",has_seed=False,split="holdout")
        rows = [dict(calibration_id="c",observed_failure=y,predictions={"overall":0.25})
                for y in (None,False)]
        score, = brier(dict(calibration_records=[sample],heldout_predictions=rows))
        self.assertEqual(score["observations"],1)
        self.assertEqual(score["brier"],0.0625)

    def test_paired_cost_and_retest(self):
        pair = dict(protocol="demo",rounds=[dict(method="MissFirst",packets_sent=4),
                                           dict(method="SharedEarlyStop",packets_sent=8)])
        row, = paired_costs(dict(order_pairs=[pair]))
        self.assertEqual(row["reduction_pct"],50)
        cases = [dict(protocol="demo", group="g", apd=dict(end_state=s))
                 for s in ("pass","fail","not_started","budget_exhausted")]
        self.assertEqual(next(retests(dict(retests=cases)))["repeat_rate"],0.5)

    def test_output(self):
        with TemporaryDirectory() as folder:
            execute(Config(DEMO, Path(folder)))
            report = json.loads((Path(folder)/"report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["mode"], "offline_replay")
            self.assertEqual(len(report["tables"]["endpoints"]),2)
