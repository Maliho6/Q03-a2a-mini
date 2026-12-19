"""Black-box tests. Each case starts its own real pair of HTTP processes."""
import json
import tempfile
import unittest
from pathlib import Path

from common import CARD_PATH, request
from start_demo import services


class DemoTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name)
        pair = services(self.out)
        self.a, self.p, self.processes = pair.__enter__()
        self.addCleanup(pair.__exit__, None, None, None)

    def plan(self, people=18, budget=1100):
        status, report = request(self.p["port"], "/plan", dict(people=people, budget=budget))
        self.assertEqual(status, 200, report)
        return report

    def test_independent_agents_and_card(self):
        self.assertNotEqual(self.p["pid"], self.a["pid"])
        self.assertNotEqual(self.p["port"], self.a["port"])
        status, card = request(self.a["port"], CARD_PATH)
        self.assertEqual(status, 200)
        self.assertEqual(card["instance"], self.a)
        self.assertEqual(card["skills"][0]["id"], "budget.check")
        self.assertEqual(card["skills"][0]["path"], "/tasks")

    def test_standard_and_trace(self):
        report = self.plan()
        r = report["result"]
        self.assertEqual((r["cost"], r["over_budget"], r["over_by"], r["max_people"]),
                         (1160, True, 60, 15))
        self.assertIn("超支 60 元", report["conclusion"])
        self.assertIn("减少 3 人", report["conclusion"])
        self.assertEqual(r["analyst"], self.a)
        self.assertEqual(r["trace_id"], report["trace_id"])
        self.assertEqual(json.loads((self.out/"result.json").read_text(encoding="utf-8")), report)
        for role, events in (("planner", ["send", "receive"]),
                             ("analyst", ["request", "response"])):
            rows = (self.out/f"{role}.jsonl").read_text(encoding="utf-8").splitlines()
            task = [e for e in map(json.loads, rows)
                    if e["trace_id"] == report["trace_id"] and e["path"] == "/tasks"]
            self.assertEqual([e["event"] for e in task], events)
            self.assertEqual(task[0]["body"], report["task"]["input"])
            self.assertEqual(task[1]["body"], r)

    def test_repeat_and_boundary(self):
        a, b, c = self.plan(), self.plan(15), self.plan()
        self.assertFalse(b["result"]["over_budget"])
        self.assertEqual(b["result"]["cost"], 1100)
        self.assertIn("可执行", b["conclusion"])
        self.assertEqual(len({a["trace_id"], b["trace_id"], c["trace_id"]}), 3)
        self.assertEqual(a["conclusion"], c["conclusion"])
        self.assertEqual(request(self.p["port"], "/latest"), (200, c))

    def test_surplus_and_insufficient_fixed_cost(self):
        self.assertIn("结余 20 元", self.plan(14)["conclusion"])
        low = self.plan(1, 700)
        self.assertEqual(low["result"]["max_people"], 0)
        self.assertIn("暂缓", low["conclusion"])

    def test_invalid_inputs_rejected_by_both(self):
        for agent, path in ((self.p, "/plan"), (self.a, "/tasks")):
            for data in ({}, {"people": 0, "budget": 1100}, {"people": 2, "budget": -1},
                         {"people": True, "budget": 1}, {"people": 2.5, "budget": 5}):
                with self.subTest(path=path, data=data):
                    self.assertEqual(request(agent["port"], path, data)[0], 400)

    def test_analyst_offline_does_not_reuse_old_result(self):
        self.plan()
        analyst = self.processes[0]
        analyst.stdin.close()
        analyst.wait(timeout=5)
        status, response = request(self.p["port"], "/plan", {"people": 18, "budget": 1100})
        self.assertEqual(status, 502)
        self.assertNotIn("result", response)
        self.assertIn("Analyst", response["error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
