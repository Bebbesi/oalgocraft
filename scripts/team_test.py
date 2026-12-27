#!/usr/bin/env python3
"""Two-player FTB team test over RCON (both players must have joined the test server once).

  python scripts/team_test.py ages A B              -> print each player's Age
  python scripts/team_test.py chapter N A [B ...]   -> player A finishes chapter N like progression_test.py does
                                                       (forced prerequisites, real relic hand-in for the final
                                                       quest) and the Age of every listed player is printed

Team setup is done by hand with FTB Teams' own commands, e.g.
  execute as A run ftbteams party create <name>   /   execute as A run ftbteams party invite B
"""
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rcon import Rcon  # noqa: E402
from progression_test import ROOT, stable_id, topo  # noqa: E402


def age(r, player):
    out = r.cmd(f"oalgocraft age get {player}")
    m = re.search(r"is in Age (\d+)", out)
    if m:
        return int(m.group(1))
    # offline player: read the stored score directly
    out = r.cmd(f"scoreboard players get {player} oalgo_age")
    m = re.search(r"has (\d+) \[", out)
    return f"{m.group(1)} (offline, stored score)" if m else out.strip()


def chapter(r, n, player):
    content = json.load(open(os.path.join(ROOT, "quests", "content", f"age_{n:02d}.json"), encoding="utf-8"))
    final_key = f"a{n:02d}_complete"
    start = age(r, player)
    r.cmd(f"clear {player}")
    for q in topo(content["quests"]):
        qid = stable_id(q["key"])
        if q["key"] != final_key:
            r.cmd(f"ftbquests change_progress {player} complete {qid}")
            continue
        r.cmd(f"ftbquests change_progress {player} reset {qid}")
        for t in q["tasks"]:
            if t["type"] == "item":
                r.cmd(f"give {player} {t['item']} {t.get('count', 1)}")
        for _ in range(30):
            if age(r, player) != start:
                break
            time.sleep(0.5)
    return start


def main():
    if len(sys.argv) < 3 or (sys.argv[1] == "chapter" and len(sys.argv) < 4) or sys.argv[1] not in ("ages", "chapter"):
        sys.exit("usage: python scripts/team_test.py ages <A> [B ...] | chapter <N> <A> [B ...]")
    r = Rcon()
    if sys.argv[1] == "ages":
        for p in sys.argv[2:]:
            print(f"{p}: Age {age(r, p)}")
    elif sys.argv[1] == "chapter":
        n, players = int(sys.argv[2]), sys.argv[3:]
        start = chapter(r, n, players[0])
        print(f"{players[0]} finished chapter {n} (was Age {start})")
        time.sleep(1)
        for p in players:
            print(f"{p}: Age {age(r, p)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
