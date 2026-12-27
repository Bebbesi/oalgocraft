#!/usr/bin/env python3
"""In-game feature checks over RCON against the local test server.

  python scripts/feature_test.py [--player Dev] [--only lock,classes,spawngate,forceload]

  lock       Puts a later-Age item straight into a hotbar slot of a survival player and times how long the Age lock
             takes to throw it out. The scan runs every 4 ticks, so this should take well under a second. An Age 1
             item in another slot must stay put.
  classes    Reads, adds to and resets the player's Class points (Pufferfish's Skills category
             puffish_skills:classes) and asks the mod to open the skill screen on the client.
  spawngate  Asks /oalgocraft spawncheck whether natural spawns next to the player would be allowed: Born in Chaos
             (Age 10) and Weeping Angels (Age 15) refused at Age 1, vanilla and Age 1 mods allowed, Born in Chaos
             allowed at Age 10.
  forceload  Force-loads a chunk far from every player, waits until vanilla `execute if loaded` passes (entity
             ticking) and checks that an item there ages exactly as fast as the game clock. Needs no player online.

The player checks need that player online. The player's Age and game mode are put back afterwards.
Exit code 0 only if every check that ran passed.
"""
import argparse
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rcon import Rcon  # noqa: E402

LATER_ITEM = "oalgocraft:singularity_sword"   # Age 16 in config/oalgocraft/ages.json
EARLY_ITEM = "minecraft:stick"                # Age 1
CATEGORY = "puffish_skills:classes"
GAME_MODES = {0: "survival", 1: "creative", 2: "adventure", 3: "spectator"}


def number(text):
    m = re.findall(r"-?\d+(?:\.\d+)?", text)
    return float(m[-1]) if m else None


def is_online(r, player):
    out = r.cmd("list")
    if ":" not in out:
        return False
    names = {name.strip() for name in out.split(":", 1)[1].split(",") if name.strip()}
    return player in names


def count(r, player, item):
    """Items of this id in the player's inventory (`clear ... 0` only counts)."""
    out = r.cmd(f"clear {player} {item} 0")
    if "No items were found" in out:
        return 0
    m = re.search(r"Found (\d+)", out)
    return int(m.group(1)) if m else None


def check_lock(r, player):
    if not is_online(r, player):
        return False, f"{player} is not online"
    m = re.search(r"is in Age (\d+)", r.cmd(f"oalgocraft age get {player}"))
    age_before = int(m.group(1)) if m else None
    mode_before = number(r.cmd(f"data get entity {player} playerGameType"))
    try:
        r.cmd(f"oalgocraft age set {player} 1")
        r.cmd(f"gamemode survival {player}")          # creative players are exempt (exempt_creative)
        r.cmd(f"clear {player} {LATER_ITEM}")
        r.cmd(f"item replace entity {player} hotbar.1 with {EARLY_ITEM}")
        t0 = time.time()
        r.cmd(f"item replace entity {player} hotbar.0 with {LATER_ITEM}")
        left, elapsed = None, None
        while time.time() - t0 < 5:
            left = count(r, player, LATER_ITEM)
            if left == 0:
                elapsed = time.time() - t0
                break
            time.sleep(0.02)
        time.sleep(1)
        early = count(r, player, EARLY_ITEM)
        dropped = "Test passed" in r.cmd(f"execute at {player} if entity @e[type=item,distance=..6,nbt={{Item:{{id:\"{LATER_ITEM}\"}}}}]")
    finally:
        r.cmd(f"kill @e[type=item,nbt={{Item:{{id:\"{LATER_ITEM}\"}}}}]")
        r.cmd(f"clear {player} {EARLY_ITEM} 1")
        if age_before:
            r.cmd(f"oalgocraft age set {player} {int(age_before)}")
        if mode_before is not None:
            r.cmd(f"gamemode {GAME_MODES.get(int(mode_before), 'survival')} {player}")
    ok = elapsed is not None and early == 1 and dropped
    return ok, (f"later-Age item removed after {elapsed * 1000:.0f} ms (RCON round trips included)" if elapsed is not None
                else f"later-Age item still in the inventory after 5 s (count {left})") + \
        f"; Age 1 item kept: {early == 1}; ejected stack on the ground: {dropped}"


def check_curios(r, player):
    """A later-Age item put straight into a Curios slot (Create's goggles, Age 8, head slot) must be ejected to the
    ground like one in the inventory."""
    if not is_online(r, player):
        return False, f"{player} is not online"
    m = re.search(r"is in Age (\d+)", r.cmd(f"oalgocraft age get {player}"))
    age_before = int(m.group(1)) if m else None
    mode_before = number(r.cmd(f"data get entity {player} playerGameType"))
    item = "create:goggles"
    ground = f"execute at {player} if entity @e[type=item,distance=..6,nbt={{Item:{{id:\"{item}\"}}}}]"
    try:
        r.cmd(f"oalgocraft age set {player} 1")
        r.cmd(f"gamemode survival {player}")
        r.cmd(f"kill @e[type=item,nbt={{Item:{{id:\"{item}\"}}}}]")
        put = r.cmd(f"curios replace head 0 {player} with {item}")
        t0, elapsed = time.time(), None
        while time.time() - t0 < 5:
            if "Test passed" in r.cmd(ground):
                elapsed = time.time() - t0
                break
            time.sleep(0.05)
        # duplication check: with the ejected copy removed, force-dropping the head slot must drop nothing
        r.cmd(f"kill @e[type=item,nbt={{Item:{{id:\"{item}\"}}}}]")
        r.cmd(f"curios drop {player} head")
        time.sleep(0.5)
        still_worn = "Test passed" in r.cmd(ground)
    finally:
        r.cmd(f"kill @e[type=item,nbt={{Item:{{id:\"{item}\"}}}}]")
        r.cmd(f"curios clear {player} head")   # leave the slot empty whatever happened
        if age_before:
            r.cmd(f"oalgocraft age set {player} {int(age_before)}")
        if mode_before is not None:
            r.cmd(f"gamemode {GAME_MODES.get(int(mode_before), 'survival')} {player}")
    ok = elapsed is not None and not still_worn
    return ok, (f"put in the head slot: {put.strip()[:70]!r}; "
                + (f"ejected to the ground after {elapsed * 1000:.0f} ms" if elapsed is not None
                   else "not on the ground after 5 s") + f"; still in the slot afterwards (duplicate): {still_worn}")


def check_classes(r, player):
    if not is_online(r, player):
        return False, f"{player} is not online"
    get = lambda: number(r.cmd(f"puffish_skills points get {player} {CATEGORY}"))  # noqa: E731
    before = get()
    if before is None:
        return False, "points get gave no number: " + r.cmd(f"puffish_skills points get {player} {CATEGORY}")[:120]
    r.cmd(f"puffish_skills points add {player} {CATEGORY} 3")
    after = get()
    r.cmd(f"puffish_skills points set {player} {CATEGORY} {int(before)}")
    restored = get()
    opened = r.cmd(f"puffish_skills open {player}")
    ok = after == before + 3 and restored == before and "nknown" not in opened and "rror" not in opened
    return ok, f"points {before:.0f} -> +3 -> {after:.0f} -> reset {restored:.0f}; open: {opened.strip()[:80]!r}"


def check_spawngate(r, player):
    """Natural spawns of later-Age monsters near an Age 1 player are refused; vanilla monsters are not; at Age 10 the
    Born in Chaos monster is allowed again. Uses /oalgocraft spawncheck (posts the spawner's own PositionCheck event)."""
    if not is_online(r, player):
        return False, f"{player} is not online"
    m = re.search(r"is in Age (\d+)", r.cmd(f"oalgocraft age get {player}"))
    age_before = int(m.group(1)) if m else None
    cases = [(1, "born_in_chaos_v1:decaying_zombie", "refused"), (1, "weeping_angels:weeping_angel", "refused"),
             (1, "minecraft:zombie", "allowed"), (1, "naturalist:alligator", "allowed"),
             (10, "born_in_chaos_v1:decaying_zombie", "allowed"), (10, "weeping_angels:weeping_angel", "refused")]
    results, ok = [], True
    try:
        for age, entity, want in cases:
            r.cmd(f"oalgocraft age set {player} {age}")
            out = r.cmd(f"oalgocraft spawncheck {entity} {player}").strip()
            got = "refused" if "spawn refused" in out else "allowed" if "spawn allowed" in out else out[:80]
            ok &= got == want
            results.append(f"Age {age} {entity.split(':')[1]}: {got}" + ("" if got == want else f" (expected {want})"))
    finally:
        if age_before:
            r.cmd(f"oalgocraft age set {player} {age_before}")
    return ok, "; ".join(results)


def check_forceload(r):
    """The force-loaded chunk must reach entity ticking (vanilla `execute if loaded` passes only then) and an item in
    it must age exactly as fast as the game clock runs: comparing with `time query gametime` makes the check immune
    to the server catching up on missed ticks, which made a fixed "about 60 in 3 s" misleading."""
    x = z = 4008                                   # chunk (250, 250): far from spawn and from the test player
    r.cmd("kill @e[tag=oalgo_probe]")
    r.cmd(f"forceload add {x} {z}")
    try:
        t0 = time.time()
        while time.time() - t0 < 120:              # the chunk may have to be generated first
            if "Test passed" in r.cmd(f"execute unless block {x} 64 {z} minecraft:structure_void"):
                break
            time.sleep(0.25)
        else:
            return False, "the force-loaded chunk did not load within 120 s"
        full_s = time.time() - t0
        while time.time() - t0 < 120:              # entities load after the blocks
            if "Test passed" in r.cmd(f"execute if loaded {x} 64 {z}"):
                break
            time.sleep(0.25)
        else:
            return False, f"blocks loaded in {full_s:.1f} s but the chunk never became entity-ticking in 120 s"
        ticking_s = time.time() - t0
        r.cmd(f"summon minecraft:item {x} 200 {z} {{Item:{{id:\"minecraft:stone\",count:1}},PickupDelay:32767,"
              f"NoGravity:1b,Tags:[\"oalgo_probe\"]}}")
        g0, a0 = number(r.cmd("time query gametime")), number(r.cmd("data get entity @e[tag=oalgo_probe,limit=1] Age"))
        time.sleep(3)
        a1, g1 = number(r.cmd("data get entity @e[tag=oalgo_probe,limit=1] Age")), number(r.cmd("time query gametime"))
    finally:
        r.cmd("kill @e[tag=oalgo_probe]")
        r.cmd(f"forceload remove {x} {z}")
    if None in (a0, a1, g0, g1):
        return False, f"could not read the probe item (Age {a0} -> {a1}, gametime {g0} -> {g1})"
    aged, clock = a1 - a0, g1 - g0
    ok = clock >= 20 and abs(aged - clock) <= 2
    return ok, f"blocks loaded in {full_s:.1f} s, entity-ticking after {ticking_s:.1f} s; item aged {aged:.0f} ticks " \
               f"while the game clock ran {clock:.0f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--player", default="Dev")
    ap.add_argument("--only", default="lock,curios,classes,spawngate,forceload")
    a = ap.parse_args()
    r = Rcon()
    checks = {"lock": lambda: check_lock(r, a.player), "curios": lambda: check_curios(r, a.player), "classes": lambda: check_classes(r, a.player),
              "spawngate": lambda: check_spawngate(r, a.player),
              "forceload": lambda: check_forceload(r)}
    failed = 0
    for name in a.only.split(","):
        ok, detail = checks[name.strip()]()
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}", flush=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
