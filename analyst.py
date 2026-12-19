"""Analyst owns the pricing rule. No dependency on Planner."""
import argparse
import json
from pathlib import Path
from common import CARD_PATH, ROOT, Handler, serve

CARD = json.loads((ROOT / "agent_card.json").read_text(encoding="utf-8"))
FIXED, UNIT = 800, 20


class Analyst(Handler):
    def route(self, method, path, data):
        if (method, path) == ("GET", CARD_PATH):
            return self.reply(200, {**CARD, "instance": self.server.identity})
        if (method, path) == ("POST", "/tasks"):
            budget = data["budget"]
            cost = FIXED + UNIT * data["people"]
            return self.reply(200, dict(
                trace_id=self.trace, analyst=self.server.identity,
                cost=cost, over_budget=cost > budget, over_by=max(cost-budget, 0),
                max_people=max(0, (budget-FIXED)//UNIT), fixed=FIXED, unit=UNIT))
        self.reply(404, {"error": "未知 Analyst 接口"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--managed", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--port", type=int, default=8701)
    parser.add_argument("--out", type=Path, default=ROOT / "runs" / "manual")
    args = parser.parse_args()
    serve("Analyst", Analyst, args.port, args.out, managed=args.managed)
