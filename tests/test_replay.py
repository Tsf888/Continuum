import copy
import unittest
from unittest.mock import patch

import lab
import plot
import replay as r


class BenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = r.replay()
        cls.tables = r.tables(cls.rows)

    def test_coverage(self):
        self.assertEqual(len(r.matrix()), 724)
        self.assertEqual(sum(v["steps"] for v in self.rows), 6666)
        r.export(self.tables)

    def test_chart(self):
        self.assertEqual(plot.graph(), (r.ROOT / "assets/comparison.svg").read_bytes())

    def test_no_generated_code_during_verification(self):
        with patch.object(r.sandbox, "docker", side_effect=AssertionError("unexpected execution")):
            r.run(r.records("interface")[0], {})

    def test_changes(self):
        a = [q for q in self.tables["paired"] if q["branch"] == "shift"]
        self.assertEqual([(x["gained"], x["lost"]) for x in a], [(1, 5), (1, 3), (3, 3)])

    def test_denominators(self):
        for x in self.tables["interface"]:
            self.assertEqual(x["n"], 72)
            self.assertEqual(x["clean_n"], 36)
            self.assertEqual(x["passed"], x["clean_ok"] + x["shift_ok"])
            self.assertEqual(x["legacy_pass"] + x["legacy_missing"] + x["legacy_fail"], 72)
        self.assertEqual(sum(x["legacy_missing"] for x in self.tables["interface"]), 16)

    def test_first_input_and_output(self):
        pairs = r.group(r.records("interface"), "task arm branch")
        self.assertEqual(len(pairs), 72)
        for rows in pairs.values():
            self.assertEqual(len(rows), 2)
            for key in ["input_sha256", "ids_sha256", "answer"]:
                self.assertEqual(rows[0]["trace"][0][key], rows[1]["trace"][0][key])

    def test_noop(self):
        data = {x["format"]: x for x in self.tables["interface"]}
        self.assertEqual((data["flat"]["noop_writes"], data["dialogue"]["noop_writes"]), (52, 63))

    def test_payload_parity(self):
        s = r.records("interface")[0]
        seq = []
        for ev in s["trace"]:
            a, b = [
                r.history.render((s["task"], s["arm"], s["branch"], fmt), seq)
                for fmt in ("flat", "dialogue")
            ]
            self.assertEqual(a[1], b[1])
            self.assertLessEqual(len(a[0][1]["content"]), 4500)
            seq.append(dict(output=ev["answer"], event=ev["event"]))

    def test_hidden_failure(self):
        d = lab.examples("stock-order", "C", "shift")
        self.assertTrue(d["flat"]["grade"]["pass"])
        self.assertEqual(d["dialogue"]["grade"]["failed"], 4)
        self.assertTrue(r.run(d["dialogue"], {})["public_pass"])

    def test_no_writes_outside_task(self):
        t = r.fixtures.Task("stock", "filter", True)
        files = t.starter()
        for p in ["legacy.py", "../escape.py", "x"]:
            self.assertIn(
                "error", r.benchmark.act(dict(tool="write", path=p, content="x"), t, files, None)
            )
        self.assertEqual(files, t.starter())

    def test_tamper_rejected(self):
        x = r.records("interface")[0]
        for m in ("source", "hash", "truncated"):
            q = copy.deepcopy(x)
            if m == "source":
                q["source_hash"] = "x"
            if m == "hash":
                q["trace"][0]["input_sha256"] = "x"
            if m == "truncated":
                q["trace"].pop()
            with self.assertRaises(ValueError):
                r.run(q, {})

    def test_history_recovered(self):
        orig = r.records("history")
        self.assertEqual(sum("sorted_before" in x for x in orig), 36)
        self.assertEqual(sum(len(x.get("sorted_before", [])) for x in orig), 39)
        self.assertTrue(all(x["steps"] <= 10 for x in orig))

    def test_budget_is_post_action(self):
        z = [q for q in self.rows if q["suite"] == "v1.0_eqtok4500"]
        self.assertEqual(len(z), 48)
        self.assertEqual((min(q["tokens"] for q in z), max(q["tokens"] for q in z)), (4531, 5478))


if __name__ == "__main__":
    unittest.main()
