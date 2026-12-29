#!/usr/bin/env python3
"""Progression smoke test over RCON: complete every quest of every chapter in dependency order and check the Age.

  python scripts/progression_test.py [--player Dev] [--from 1] [--to 16] [--reset]

The player must be online on the test server. For each chapter N the player's Age must stay N while the chapter's
quests are completed and become N+1 exactly when its final quest (aNN_complete) completes; chapter 16 has no Age
unlock. Uses `ftbquests change_progress <player> complete <quest>` (FTB Quests' own admin command), so it tests the
quest -> Age bridge of the core mod, not the gameplay needed to finish each task.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rcon import Rcon  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def stable_id(key):  # same as gen_quests.quest_ids()
    raw = int.from_bytes(hashlib.sha256(("oalgocraft:quest:" + key).encode()).digest()[:8], "big") & 0x7FFFFFFFFFFFFFFF
    return f"{raw or 1:016X}"


def chapter_id_from_text(text):
    """Extract the top-level 16-hex chapter id from either JSON5 ("id": "...") or legacy SNBT (id: "...")."""
    m = re.search(r'^[ \t]+"?id"?:\s*"([0-9A-F]{16})"', text, re.M)
    if not m:
        raise ValueError("chapter id not found in chapter file")
    return m.group(1)


def class_points(r, player):
    """Pufferfish's Skills points of the Class category, or None if the command output has no number."""
    out = r.cmd(f"puffish_skills points get {player} puffish_skills:classes")
    m = re.findall(r"-?\d+", out)
    return int(m[-1]) if m else None


def topo(quests):
    by_key = {q["key"]: q for q in quests}
    done, order = set(), []

    def visit(k, stack=()):
        if k in done or k not in by_key:
            return
        if k in stack:
            raise SystemExit("dependency cycle at " + k)
        for d in by_key[k].get("depends_on", []):
            visit(d, stack + (k,))
        done.add(k)
        order.append(by_key[k])

    for q in quests:
        visit(q["key"])
    return order


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--player", default="Dev")
    ap.add_argument("--from", dest="first", type=int, default=1)
    ap.add_argument("--to", dest="last", type=int, default=16)
    ap.add_argument("--reset", action="store_true", help="reset all quest progress and set Age 1 first")
    a = ap.parse_args()
    with open(os.path.join(ROOT, "config", "oalgocraft", "age_unlock_quests.json"), encoding="utf-8") as fh:
        unlocks = json.load(fh)
    with Rcon() as r:
        def age():
            out = r.cmd(f"oalgocraft age get {a.player}")
            m = re.search(r"is in Age (\d+)", out)
            if not m:
                raise SystemExit("cannot read Age: " + out)
            return int(m.group(1))

        if a.reset:
            chapters_dir = os.path.join(ROOT, "config", "ftbquests", "quests", "chapters")
            age_chaps = sorted(f for f in os.listdir(chapters_dir) if re.match(r"^\d\d_", f))
            for n in range(1, 17):
                chap = age_chaps[n - 1]
                with open(os.path.join(chapters_dir, chap), encoding="utf-8") as fh:
                    cid = chapter_id_from_text(fh.read())
                print("reset chapter", n, r.cmd(f"ftbquests change_progress {a.player} reset {cid}").strip()[:80])
            print(r.cmd(f"oalgocraft age set {a.player} 1").strip())
        failures = []
        prev_pts = class_points(r, a.player)
        for n in range(a.first, a.last + 1):
            with open(os.path.join(ROOT, "quests", "content", f"age_{n:02d}.json"), encoding="utf-8") as fh:
                content = json.load(fh)
            order = topo(content["quests"])
            final_key = f"a{n:02d}_complete"
            start = age()
            if start != n:
                failures.append(f"chapter {n}: Age is {start} before the chapter, expected {n}")
            final_done = False
            r.cmd(f"clear {a.player}")
            for q in order:
                qid = stable_id(q["key"])
                if q["key"] == final_key:
                    # Like a player: carry the relic(s). FTB Quests detects them and completes the quest itself.
                    # (`change_progress complete` force-completes without firing FTB's completion event, so the Age
                    # bridge only sees it at the next login; see ITEM_RESTRICTIONS.md.)
                    r.cmd(f"ftbquests change_progress {a.player} reset {qid}")
                    for t in q["tasks"]:
                        if t["type"] == "item":
                            r.cmd(f"give {a.player} {t['item']} {t.get('count', 1)}")
                    for _ in range(30):
                        if age() != n or n == 16:
                            break
                        time.sleep(0.5)
                    time.sleep(1.5 if n == 16 else 0)
                    out = "relic handed in"
                else:
                    out = r.cmd(f"ftbquests change_progress {a.player} complete {qid}").strip()
                now = age()
                final_done = final_done or q["key"] == final_key
                expected = min(n + 1, 16) if final_done else n
                if q["key"] == final_key and n < 16 and unlocks.get(str(n + 1)) != qid:
                    failures.append(f"chapter {n}: unlock map says {unlocks.get(str(n + 1))} for Age {n + 1}, final quest is {qid}")
                if now != expected:
                    failures.append(f"chapter {n}: after {q['key']} ({qid}) Age is {now}, expected {expected} [{out[:80]}]")
            end = age()
            pts = class_points(r, a.player)
            if pts is not None and prev_pts is not None and pts - prev_pts != 2:
                failures.append(f"chapter {n}: class points went {prev_pts} -> {pts}, expected +2 (auto-claimed reward)")
            prev_pts = pts
            print(f"chapter {n:2d}: {len(order)} quests completed, Age {start} -> {end}, class points {pts}", flush=True)
    print("FAILURES:" if failures else "PASS: every chapter raised the Age exactly once, at its final quest")
    for f in failures:
        print("  " + f)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
