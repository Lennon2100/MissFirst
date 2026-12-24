import csv
import io
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from budget_report import REFERENCE, write_report


class BudgetReportTest(unittest.TestCase):
    def test_paper(self):
        out = io.StringIO()
        write_report(out)
        rows = list(csv.DictReader(io.StringIO(out.getvalue())))
        self.assertEqual(len(rows), 12)
        self.assertEqual({(r["protocol"], r["method"], int(r["Bprefix"])) for r in rows},
                         {(p,m,b) for p in ("ICMPv6","TCP/80")
                          for m in ("Luori","Gungnir") for b in (10,30,50)})
        self.assertEqual(rows[5]["nominal_packets"], "167921664")
        self.assertEqual(rows[-1]["nominal_packets"], "176261632")
        self.assertTrue(all(not r["actual_packets"] and not r["net_addresses"] for r in rows))

    def test_partial_round_is_not_a_paper_unit(self):
        with TemporaryDirectory() as d:
            data = Path(d)/"runs.csv"
            data.write_text((REFERENCE/"local_runs_template.csv").read_text().strip()+
                            "\nexample,ICMPv6,synthetic,4,,17,2,1,18446744073709551616,8\n")
            out = io.StringIO()
            write_report(out, data)
            row = list(csv.DictReader(io.StringIO(out.getvalue())))[-1]
            self.assertEqual(row["packet_equivalents_16"], "1.0625")
            self.assertEqual(row["BTotal"], "")
            self.assertEqual(row["nominal_packets"], "")
            self.assertEqual(row["CovSpace"], "18446744073709551616")
            self.assertEqual(row["routing_pct"], "50.000000")
