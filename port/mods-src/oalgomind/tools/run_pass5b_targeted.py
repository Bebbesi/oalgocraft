#!/usr/bin/env python3
"""Targeted Pass 5b verification runner for the local MC 26.4 client.

Runs:
  1. Optional mod JAR audit / sync (--sync-bundle-dir, --w3-stage-dir; read-only by default)
  2. TitleScreen -> p0_dh_config (Distant Horizons Config GUI; supports PauseScreen fallback too)
  3. Fresh superflat world OalgoMind_QA_Pass5b + 63-schematic oalgolab datapack + server-tick readiness wait
  4. p0_functional_storage (Oak Drawer 2x2 + Compacting Drawer straight-on close-ups)
  5. p0_ie_hammer (fresh Engineer's Hammer forming + live plate_iron & gravel production)
  6. Only the requested --factories grouped into their matching suites (with MC-death fast-abort!)
  7. log_audit -> qa_outputs/pass5b/summary_pass5b.json -> clean MC shutdown

Default --factories covers the 5 Pass 5 failures + 6 unrun part3 factories (11 total):
  d4_refined_storage_factory,
  d10_pnc_pressure_chamber,
  d15_create_sifter_diesel_slice,
  d16_mekanism_chemicals_multiblocks,
  d18_ie_coke_blast_alloy_cloche,
  d18_if_latex_plastic_mycelial,
  d18_oritech_full_production,
  d19_enderio_conduits_line,
  d19_pnc_active_production,
  d20_endgame_tinkers_flux_rftools,
  d20_storage_functional_showcase
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from run_all_qa import (  # noqa: E402
    ALL_SUITES,
    DEFAULT_GAME_DIR,
    SCHEMATICS_DIR,
    ensure_world_and_datapack,
    list_crash_reports,
    log,
    run_launcher,
    wait_for_client,
    wait_for_title_screen_ready,
)
from run_pass5_full_sweep import (  # noqa: E402
    _wait_server_ready,
    audit_or_sync_mods,
    collect_log_audit,
    run_suite_monitored,
    verify_48_chunk_flight,
    verify_dh_config_on_title,
    verify_functional_storage_closeups,
    verify_ie_hammer_forming_and_production,
)

DEFAULT_FACTORIES = (
    "d4_refined_storage_factory",
    "d10_pnc_pressure_chamber",
    "d15_create_sifter_diesel_slice",
    "d16_mekanism_chemicals_multiblocks",
    "d18_ie_coke_blast_alloy_cloche",
    "d18_if_latex_plastic_mycelial",
    "d18_oritech_full_production",
    "d19_enderio_conduits_line",
    "d19_pnc_active_production",
    "d20_endgame_tinkers_flux_rftools",
    "d20_storage_functional_showcase",
)

DISTRICT_TO_SUITE: dict[str, str] = {
    "D1": "d1_d3",
    "D1_COMM": "d1_d3",
    "D2": "d1_d3",
    "D3": "d1_d3",
    "D4": "d4_d8",
    "D5": "d4_d8",
    "D6": "d4_d8",
    "D7": "d4_d8",
    "D8": "d4_d8",
    "D9": "d9_d11",
    "D10": "d9_d11",
    "D11": "d9_d11",
    "D12": "d12_d14",
    "D13": "d12_d14",
    "D14": "d12_d14",
    "D15": "d15_d20",
    "D16": "d15_d20",
    "D17": "d15_d20",
    "D18": "d15_d20",
    "D19": "d15_d20",
    "D20": "d15_d20",
}

SUITE_ORDER = ("d1_d3", "d4_d8", "d9_d11", "d12_d14", "d15_d20")


def load_factory_to_suite_map() -> dict[str, str]:
    mapping: dict[str, str] = {}
    for mf_name in ("manifest_part1.json", "manifest_part2.json", "manifest_part3.json"):
        mf_path = SCHEMATICS_DIR / mf_name
        if not mf_path.is_file():
            continue
        data = json.loads(mf_path.read_text(encoding="utf-8"))
        for entry in data.get("schematics") or []:
            nm = str(entry.get("name") or "").strip()
            dist = str(entry.get("district") or "").strip().upper()
            suite = DISTRICT_TO_SUITE.get(dist)
            if nm and suite:
                mapping[nm] = suite
    return mapping


def group_factories_by_suite(factories: list[str], factory_map: dict[str, str]) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = {}
    unknown: list[str] = []
    for name in factories:
        suite = factory_map.get(name)
        if not suite:
            unknown.append(name)
            continue
        grouped.setdefault(suite, []).append(name)
    if unknown:
        raise ValueError(f"Unknown factory schematic name(s): {unknown}")
    return {k: grouped[k] for k in SUITE_ORDER if k in grouped}


def main() -> int:
    ap = argparse.ArgumentParser(description="Fast targeted Pass 5b runner for the local MC 26.4 client")
    ap.add_argument("--world", default="OalgoMind_QA_Pass5b")
    ap.add_argument("--reuse-world", action="store_true")
    ap.add_argument(
        "--factories",
        default=",".join(DEFAULT_FACTORIES),
        help="Comma-separated schematic names to verify (grouped automatically by suite).",
    )
    ap.add_argument("--sync-bundle-dir", type=Path, default=None, help="Optional base bundle JAR directory to sync")
    ap.add_argument("--w3-stage-dir", type=Path, default=None, help="Optional w3-stage JAR directory overlaid after base bundle")
    ap.add_argument("--skip-dh", action="store_true")
    ap.add_argument("--skip-fs", action="store_true")
    ap.add_argument("--skip-hammer", action="store_true")
    ap.add_argument("--include-flight", action="store_true", help="Optionally capture 48-chunk flight shots after suites")
    ap.add_argument("--out-subdir", default="pass5b")
    ap.add_argument("--dry-run", action="store_true", help="Validate factory->suite grouping and mods without launching MC")
    ap.add_argument("--no-stop", action="store_true")
    args = ap.parse_args()

    wanted_factories = [f.strip() for f in args.factories.split(",") if f.strip()]
    factory_map = load_factory_to_suite_map()
    grouped = group_factories_by_suite(wanted_factories, factory_map)

    out_dir = REPO_ROOT / "qa_outputs" / args.out_subdir
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = out_dir / "summary_pass5b.json"
    game_dir = DEFAULT_GAME_DIR

    if args.dry_run:
        preview = {
            "dry_run": True,
            "world": args.world,
            "reuse_world": args.reuse_world,
            "factory_count": len(wanted_factories),
            "grouped_suites": grouped,
            "summary_path": str(summary_path),
        }
        print(json.dumps(preview, indent=2))
        return 0

    crashes_before = list_crash_reports(game_dir)
    mods_info = audit_or_sync_mods(game_dir, args.sync_bundle_dir, args.w3_stage_dir)

    lproc = run_launcher(["--wait-title-screen", "--no-console-window", "--timeout", "240"], timeout=280.0)
    if lproc.returncode != 0:
        raise SystemExit(f"Launcher failed: {lproc.returncode}")

    summary: dict[str, Any] = {
        "world": args.world,
        "factories_requested": wanted_factories,
        "grouped_suites": grouped,
        "mods": mods_info,
        "suites": {},
        "mc_aborted": False,
    }
    try:
        client = wait_for_client(game_dir, timeout=60.0)
        wait_for_title_screen_ready(client, game_dir, timeout=180.0)

        if not args.skip_dh:
            summary["p0_dh_config"] = verify_dh_config_on_title(
                client, out_dir, allow_in_world_pause=True, game_dir=game_dir,
            )
            summary_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")

        summary["world_setup"] = ensure_world_and_datapack(
            client, game_dir, args.world, reuse_world=args.reuse_world, jei_settle_seconds=12.0,
        )
        summary["server_ready_after_setup"] = _wait_server_ready(client, timeout_s=60.0)

        if not args.skip_fs:
            summary["p0_functional_storage"] = verify_functional_storage_closeups(client, out_dir)
            summary_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")

        if not args.skip_hammer:
            summary["p0_ie_hammer"] = verify_ie_hammer_forming_and_production(client, out_dir)
            summary_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")

        suite_map = {s.key: s for s in ALL_SUITES}
        for suite_key, names in grouped.items():
            spec = suite_map[suite_key]
            only_csv = ",".join(names)
            log(f"\n================ PASS 5B SUITE: {suite_key} ({len(names)} factories: {only_csv}) ================")
            sres = run_suite_monitored(spec, game_dir, out_dir, only_csv)
            summary["suites"][suite_key] = sres
            summary_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
            if sres.get("mcDead"):
                summary["mc_aborted"] = True
                summary["abort_reason"] = f"suite={suite_key}: {sres.get('abortReason')}"
                log(f"[ABORT] Stopping remaining suites because MC died in {suite_key}: {sres.get('abortReason')}")
                break

        if args.include_flight and not summary["mc_aborted"]:
            summary["p0_flight_48_chunks"] = verify_48_chunk_flight(client, out_dir)
            summary_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")

    finally:
        summary["log_audit"] = collect_log_audit(game_dir, crashes_before)
        summary_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
        la = summary["log_audit"]
        log(f"\n=== PASS 5B COMPLETE -> {summary_path} ===")
        log(
            f"  mc_aborted={summary['mc_aborted']} "
            f"new_crashes={len(la['new_crash_reports'])} "
            f"crash_shield={la['crash_shield_hits']} "
            f"infinity_backpack={la['infinity_backpack_warns']} "
            f"VerifyError={la['verify_errors']} "
            f"mod_errors={len(la['non_mojang_errors'])}"
        )
        if not args.no_stop:
            log("Stopping MC cleanly...")
            run_launcher(["--stop"], timeout=60.0)

    if summary["mc_aborted"]:
        return 1
    p0_checks = [k for k in ("p0_dh_config", "p0_functional_storage", "p0_ie_hammer") if k in summary]
    p0_ok = all(bool(summary[k].get("passed")) for k in p0_checks)
    suites_ok = all(int(v.get("exitCode", 1)) == 0 for v in summary["suites"].values())
    return 0 if (p0_ok and suites_ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())
