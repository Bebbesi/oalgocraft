#!/usr/bin/env python3
"""Black-box Gate 1 verification script for the OalgoCraft 26.4 modpack audit & sync.

Checks:
  1. Live mods/ directory integrity:
     - Exact expected .jar count (default: 127 for post-s70 R2 client pool; override via --expected-count, e.g. 110 for dedicated server)
     - Every jar is a valid zip archive (CRC testzip == None, no duplicate entries)
     - 0 JAR signature files (META-INF/*.SF, *.RSA, *.DSA, *.EC)
     - Nested META-INF/jarjar/*.jar entries stored uncompressed (ZIP_STORED)
     - 0 duplicate outer modIds across jars
  2. Optional audit markdown coverage (when present, or mandatory with --require-audit):
     - Covers 100% of the live jar filenames
  3. Repo & patch-manifest compatibility gates (all must exit 0):
     - port/tools/jar_patches.py check
     - scripts/ci_checks.py
     - scripts/ci_coverage.py --list
     - scripts/agents.py validate
     - Optional --with-unit-tests (test_agents.py, test_ci.py)
  4. Optional --check-sync mode:
     - 1:1 SHA-256 parity across live mods/, an optional local mirror dir (--mirror-dir or
       OALGO_MIRROR_DIR; part-01..part-10, 0 duplicates, 0 obsolete jars, <= 50 jars per part),
       and Cloudflare R2 `mod` bucket (ETag == local MD5, ContentLength == size,
       x-amz-meta-sha256 == local SHA-256).
  5. Optional --check-log mode:
     - Summarizes latest.log FATAL/ERROR/WARN counts and RegistryDataLoader errors.

Usage:
    python port/tools/verify_pack_audit.py
    python port/tools/verify_pack_audit.py --check-sync --mirror-dir <dir> --check-log
"""

import argparse
import collections
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tomllib
import zipfile

try:
    import boto3
    from botocore.config import Config as BotoConfig
except ImportError:
    boto3 = None
    BotoConfig = None

from jar_tools import is_signature_entry

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_EXPECTED_COUNT = 127
DEFAULT_IO_WORKERS = max(1, min(os.cpu_count() or 4, 4))
DEFAULT_R2_ENDPOINT = os.environ.get("OALGO_R2_ENDPOINT", "")
DEFAULT_R2_BUCKET = "mod"

BASELINE_LOG = {
    "fatal": 0,
    "error": 0,
    "warn": 0,
    "registry_errors": 0,
}


def default_client_root() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA", "")
    return Path(local_app_data) / "OalgoCraft" / "_client"


def default_mirror_dir() -> Path | None:
    env = os.environ.get("OALGO_MIRROR_DIR", "").strip()
    return Path(env) if env else None


def file_hashes(path: Path) -> tuple[str, str, int]:
    h_sha256 = hashlib.sha256()
    h_md5 = hashlib.md5()
    size = 0
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h_sha256.update(chunk)
            h_md5.update(chunk)
            size += len(chunk)
    return h_sha256.hexdigest(), h_md5.hexdigest(), size


def _inspect_one_jar(jp: Path) -> tuple[str, list[str], list[str]]:
    errors: list[str] = []
    mod_ids: list[str] = []
    try:
        with zipfile.ZipFile(jp, "r") as zf:
            bad_entry = zf.testzip()
            if bad_entry is not None:
                errors.append(f"corrupt zip entry in {jp.name}: {bad_entry}")
            infos = zf.infolist()
            names = [info.filename for info in infos]
            if len(names) != len(set(names)):
                errors.append(f"duplicate ZIP entries found in {jp.name}")
            sigs = [n for n in names if is_signature_entry(n)]
            if sigs:
                errors.append(f"JAR signature files found in {jp.name}: {sigs}")
            compressed_jij = [
                info.filename
                for info in infos
                if info.filename.lower().startswith("meta-inf/jarjar/")
                and info.filename.lower().endswith(".jar")
                and info.compress_type != zipfile.ZIP_STORED
            ]
            if compressed_jij:
                errors.append(f"compressed nested jarjar entries in {jp.name}: {compressed_jij}")
            for meta in ("META-INF/neoforge.mods.toml", "META-INF/mods.toml"):
                if meta in names:
                    data = tomllib.loads(zf.read(meta).decode("utf-8", errors="ignore"))
                    for mod in data.get("mods", []):
                        mid = mod.get("modId")
                        if mid:
                            mod_ids.append(mid)
    except zipfile.BadZipFile as exc:
        errors.append(f"invalid zip archive {jp.name}: {exc}")
    except Exception as exc:
        errors.append(f"failed inspecting {jp.name}: {exc}")
    return jp.name, mod_ids, errors


def check_live_mods(mods_dir: Path, expected_count: int) -> tuple[bool, list[Path], list[str]]:
    errors: list[str] = []
    if not mods_dir.is_dir():
        return False, [], [f"mods directory not found: {mods_dir}"]

    jars = sorted(mods_dir.glob("*.jar"))
    if len(jars) != expected_count:
        errors.append(f"jar count mismatch in {mods_dir}: got {len(jars)}, expected {expected_count}")

    mod_owners: dict[str, list[str]] = {}
    with ThreadPoolExecutor(max_workers=min(DEFAULT_IO_WORKERS, max(1, len(jars)))) as pool:
        results = list(pool.map(_inspect_one_jar, jars))
    for jar_name, mod_ids, jar_errors in results:
        errors.extend(jar_errors)
        for mid in mod_ids:
            mod_owners.setdefault(mid, []).append(jar_name)

    dup_mods = {mid: owners for mid, owners in mod_owners.items() if len(set(owners)) > 1}
    for mid, owners in sorted(dup_mods.items()):
        errors.append(f"duplicate outer modId '{mid}': {sorted(set(owners))}")

    return len(errors) == 0, jars, errors


def check_audit_markdown(audit_file: Path, jars: list[Path], require_audit: bool) -> tuple[bool, str]:
    if not audit_file.is_file():
        if require_audit:
            return False, f"FAIL audit doc missing: {audit_file}"
        return True, f"SKIP audit doc not present yet: {audit_file}"

    text = audit_file.read_text(encoding="utf-8", errors="replace")
    missing = [jp.name for jp in jars if jp.name not in text]
    extra_src = [
        name for name in (
            "oalgocraft-core", "oalgocraft-client", "create-control",
            "create-low-heated", "latexcraft", "techoptimizer", "scalablelux", "oalgomind",
        ) if name not in text
    ]
    if missing:
        sample = ", ".join(missing[:10])
        return False, f"FAIL {audit_file.name}: {len(missing)}/{len(jars)} jars missing (e.g. {sample})"
    note = "" if not extra_src else f" (note: repo modsrc not mentioned: {', '.join(extra_src)})"
    return True, f"PASS {audit_file.name}: covers {len(jars)}/{len(jars)} live jars{note}"


def run_repo_command(label: str, cmd: list[str], cwd: Path) -> tuple[bool, str]:
    res = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    out = (res.stdout or "") + ("\n" + res.stderr if res.stderr else "")
    lines = [l.strip() for l in out.splitlines() if l.strip()]
    tail = lines[-1] if lines else f"rc={res.returncode}"
    if res.returncode != 0:
        detail = "\n".join(lines[-20:])
        return False, f"FAIL {label} (rc={res.returncode}): {tail}\n{detail}"
    return True, f"PASS {label}: {tail}"


def check_mirror_sync(
    mirror_dir: Path | None, live_sha: dict[str, tuple[str, str, int]], expected_count: int
) -> tuple[bool, list[str], str]:
    errors: list[str] = []
    if mirror_dir is None:
        return False, ["mirror directory not provided; pass --mirror-dir or set OALGO_MIRROR_DIR"], "FAIL mirror (not configured)"
    if not mirror_dir.is_dir():
        return False, [f"mirror directory not found: {mirror_dir}"], "FAIL mirror missing"

    stray_root_jars = list(mirror_dir.glob("*.jar"))
    if stray_root_jars:
        errors.append(f"stray jars directly in {mirror_dir}: {[p.name for p in stray_root_jars]}")

    parts = [f"part-{i:02d}" for i in range(1, 11)]
    seen: dict[str, list[Path]] = {}
    part_counts: dict[str, int] = {}

    for part in parts:
        pdir = mirror_dir / part
        if not pdir.is_dir():
            errors.append(f"missing part directory: {pdir}")
            part_counts[part] = 0
            continue
        pjars = sorted(pdir.rglob("*.jar"))
        part_counts[part] = len(pjars)
        if len(pjars) > 50:
            errors.append(f"{part} exceeds 50 jars ({len(pjars)})")
        for jp in pjars:
            seen.setdefault(jp.name, []).append(jp)

    # Check any unexpected extra folders containing jars
    for sub in sorted(mirror_dir.iterdir()):
        if sub.is_dir() and sub.name not in parts:
            extra_sub_jars = list(sub.rglob("*.jar"))
            if extra_sub_jars:
                errors.append(f"jars found outside part-01..part-10 in {sub.name}: {len(extra_sub_jars)}")

    dups = {name: paths for name, paths in seen.items() if len(paths) > 1}
    if dups:
        sample = {k: [str(p.relative_to(mirror_dir)) for p in v] for k, v in sorted(dups.items())[:10]}
        errors.append(f"{len(dups)} duplicate jar filename(s) in mirror: {sample}")

    live_names = set(live_sha)
    mirror_names = set(seen)
    missing = sorted(live_names - mirror_names)
    obsolete = sorted(mirror_names - live_names)
    if missing:
        errors.append(f"{len(missing)} jar(s) missing in mirror: {missing[:10]}")
    if obsolete:
        errors.append(f"{len(obsolete)} obsolete jar(s) in mirror: {obsolete[:10]}")

    mismatches: list[str] = []
    common_unique = [name for name in sorted(live_names & mirror_names) if len(seen[name]) == 1]
    if common_unique:
        with ThreadPoolExecutor(max_workers=min(DEFAULT_IO_WORKERS, len(common_unique))) as pool:
            mirror_hashes = list(pool.map(lambda n: (n, file_hashes(seen[n][0])), common_unique))
        for name, (m_sha, _, m_size) in mirror_hashes:
            l_sha, _, l_size = live_sha[name]
            if m_sha != l_sha or m_size != l_size:
                mismatches.append(f"{name} (live={l_sha[:12]}:{l_size}, mirror={m_sha[:12]}:{m_size})")
    if mismatches:
        errors.append(f"{len(mismatches)} SHA-256/size mismatch(es) in mirror: {mismatches[:10]}")

    total_jars = sum(part_counts.values())
    if total_jars != expected_count:
        errors.append(f"mirror total jars={total_jars}, expected {expected_count}")

    summary = (
        f"{'PASS' if not errors else 'FAIL'} mirror sync: total={total_jars}, "
        f"unique={len(mirror_names)}, dups={len(dups)}, missing={len(missing)}, "
        f"obsolete={len(obsolete)}, hash_mismatches={len(mismatches)}"
    )
    return len(errors) == 0, errors, summary


def load_r2_credentials(args: argparse.Namespace) -> tuple[str, str, str, str]:
    endpoint = args.r2_endpoint or os.environ.get("OALGO_R2_ENDPOINT") or DEFAULT_R2_ENDPOINT
    bucket = args.r2_bucket or os.environ.get("OALGO_R2_BUCKET") or DEFAULT_R2_BUCKET
    ak = (
        args.r2_access_key
        or os.environ.get("OALGO_R2_ACCESS_KEY")
        or os.environ.get("R2_ACCESS_KEY_ID")
        or os.environ.get("AWS_ACCESS_KEY_ID")
        or ""
    )
    sk = (
        args.r2_secret_key
        or os.environ.get("OALGO_R2_SECRET_KEY")
        or os.environ.get("R2_SECRET_ACCESS_KEY")
        or os.environ.get("AWS_SECRET_ACCESS_KEY")
        or ""
    )
    if args.r2_config and Path(args.r2_config).is_file():
        cfg = json.loads(Path(args.r2_config).read_text(encoding="utf-8"))
        endpoint = cfg.get("endpoint", endpoint)
        bucket = cfg.get("bucket", bucket)
        ak = ak or cfg.get("access_key", "")
        sk = sk or cfg.get("secret_key", "")
    return endpoint, bucket, ak, sk


def check_r2_sync(
    args: argparse.Namespace, live_sha: dict[str, tuple[str, str, int]], expected_count: int
) -> tuple[bool, list[str], str]:
    if boto3 is None or BotoConfig is None:
        return False, ["boto3 is required for R2 sync verification"], "FAIL R2 (boto3 missing)"

    endpoint, bucket, ak, sk = load_r2_credentials(args)
    if not endpoint:
        return (
            False,
            [
                "R2 endpoint not provided; pass --r2-endpoint, "
                "--r2-config, or set OALGO_R2_ENDPOINT (or use --skip-r2)."
            ],
            "FAIL R2 (missing endpoint)",
        )
    if not (ak and sk):
        return (
            False,
            [
                "R2 credentials not provided; pass --r2-access-key/--r2-secret-key, "
                "--r2-config, or set OALGO_R2_ACCESS_KEY / OALGO_R2_SECRET_KEY (or use --skip-r2)."
            ],
            "FAIL R2 (missing credentials)",
        )

    s3 = boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=ak,
        aws_secret_access_key=sk,
        region_name="auto",
        config=BotoConfig(signature_version="s3v4"),
    )

    remote_objs: dict[str, tuple[int, str]] = {}
    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket):
        for obj in page.get("Contents", []):
            key = obj["Key"]
            etag = str(obj.get("ETag", "")).strip('"').lower()
            size = int(obj.get("Size", 0))
            remote_objs[key] = (size, etag)

    errors: list[str] = []
    if len(remote_objs) != expected_count:
        errors.append(f"R2 object count={len(remote_objs)}, expected {expected_count}")

    live_names = set(live_sha)
    remote_keys = set(remote_objs)
    missing = sorted(live_names - remote_keys)
    extra = sorted(remote_keys - live_names)
    if missing:
        errors.append(f"{len(missing)} jar(s) missing in R2 '{bucket}': {missing[:10]}")
    if extra:
        errors.append(f"{len(extra)} stale/extra key(s) in R2 '{bucket}': {extra[:10]}")

    etag_mismatches: list[str] = []
    sha_mismatches: list[str] = []

    common = sorted(live_names & remote_keys)
    for key in common:
        l_sha, l_md5, l_size = live_sha[key]
        r_size, r_etag = remote_objs[key]
        if r_size != l_size or r_etag != l_md5:
            etag_mismatches.append(f"{key} (local={l_md5}:{l_size}, r2={r_etag}:{r_size})")

    def head_one(key: str) -> tuple[str, str]:
        resp = s3.head_object(Bucket=bucket, Key=key)
        meta = {k.lower(): v for k, v in resp.get("Metadata", {}).items()}
        return key, meta.get("sha256", "").lower()

    with ThreadPoolExecutor(max_workers=16) as pool:
        futures = [pool.submit(head_one, key) for key in common]
        for fut in as_completed(futures):
            key, r_sha = fut.result()
            l_sha = live_sha[key][0]
            if r_sha != l_sha:
                sha_mismatches.append(f"{key} (local={l_sha[:12]}, r2_meta={r_sha[:12] or 'missing'})")

    if etag_mismatches:
        errors.append(f"{len(etag_mismatches)} R2 ETag/size mismatch(es): {etag_mismatches[:10]}")
    if sha_mismatches:
        errors.append(f"{len(sha_mismatches)} R2 x-amz-meta-sha256 mismatch(es): {sha_mismatches[:10]}")

    summary = (
        f"{'PASS' if not errors else 'FAIL'} R2 '{bucket}' sync: objects={len(remote_objs)}, "
        f"missing={len(missing)}, extra={len(extra)}, etag_mismatches={len(etag_mismatches)}, "
        f"sha256_meta_mismatches={len(sha_mismatches)}"
    )
    return len(errors) == 0, errors, summary


def summarize_latest_log(log_file: Path, strict_log: bool) -> tuple[bool, list[str]]:
    if not log_file.is_file():
        return False, [f"FAIL latest.log not found: {log_file}"]

    lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
    fatal_count = 0
    error_count = 0
    warn_count = 0
    reg_err_count = 0
    err_cats: collections.Counter[str] = collections.Counter()
    warn_cats: collections.Counter[str] = collections.Counter()

    cat_re = re.compile(r"\] \[([^/\]]+)/(FATAL|ERROR|WARN)\](?:\s*\[([^\]]*)\])?:\s*(.*)$")
    for line in lines:
        m = cat_re.search(line)
        if m:
            thread_name, level, logger_name, msg = m.group(1), m.group(2), (m.group(3) or "").rstrip("/"), m.group(4)
            short_msg = re.sub(r"\s+", " ", msg)[:90]
            prefix = f"{thread_name}/{logger_name}" if logger_name else thread_name
            key = f"{prefix}: {short_msg}"
            if level == "FATAL":
                fatal_count += 1
            elif level == "ERROR":
                error_count += 1
                err_cats[key] += 1
            elif level == "WARN":
                warn_count += 1
                warn_cats[key] += 1
        if (
            "Registry loading errors:" in line
            or "ReportedException: Registry Loading" in line
            or "Failed to parse element" in line
            or "Unbound values in registry" in line
        ):
            reg_err_count += 1

    report = [
        f"LOG SUMMARY ({log_file}, {len(lines)} lines):",
        f"  FATAL: {fatal_count} (baseline {BASELINE_LOG['fatal']}, delta {fatal_count - BASELINE_LOG['fatal']:+d})",
        f"  ERROR: {error_count} (baseline {BASELINE_LOG['error']}, delta {error_count - BASELINE_LOG['error']:+d})",
        f"  WARN:  {warn_count} (baseline {BASELINE_LOG['warn']}, delta {warn_count - BASELINE_LOG['warn']:+d})",
        f"  Registry-loading markers: {reg_err_count} (baseline errors {BASELINE_LOG['registry_errors']})",
    ]
    if err_cats:
        report.append("  Top ERROR categories:")
        for k, cnt in err_cats.most_common(8):
            report.append(f"    {cnt:5d}  {k}")
    if warn_cats:
        report.append("  Top WARN categories:")
        for k, cnt in warn_cats.most_common(8):
            report.append(f"    {cnt:5d}  {k}")

    ok = True
    if strict_log and (fatal_count > 0 or reg_err_count > 0):
        ok = False
    return ok, report


def main() -> int:
    parser = argparse.ArgumentParser(description="Black-box Gate 1 verifier for OalgoCraft 26.4 modpack audit & sync.")
    parser.add_argument("--client-root", default=str(default_client_root()), help="OalgoCraft _client directory.")
    parser.add_argument("--mods-dir", help="Override live mods/ directory.")
    parser.add_argument(
        "--expected-count",
        type=int,
        default=DEFAULT_EXPECTED_COUNT,
        help=f"Expected jar count (default: {DEFAULT_EXPECTED_COUNT}).",
    )
    parser.add_argument(
        "--audit-file",
        default=str(REPO_ROOT / "port" / "AUDIT_324_MODS.md"),
        help="Optional audit markdown file path.",
    )
    parser.add_argument("--require-audit", action="store_true", help="Fail if --audit-file does not exist.")
    parser.add_argument("--mods-only", action="store_true", help="Skip repo CI/compat script checks.")
    parser.add_argument("--with-unit-tests", action="store_true", help="Also run test_agents.py and test_ci.py.")
    parser.add_argument("--check-sync", action="store_true", help="Verify 1:1 parity across mods/, optional mirror dir, and R2.")
    parser.add_argument("--mirror-dir", default=None, help="Local split mirror directory (or set OALGO_MIRROR_DIR).")
    parser.add_argument("--skip-r2", action="store_true", help="Skip R2 check during --check-sync.")
    parser.add_argument("--r2-endpoint", help="Cloudflare R2 endpoint URL.")
    parser.add_argument("--r2-bucket", help="Cloudflare R2 bucket name (default: mod).")
    parser.add_argument("--r2-access-key", help="Cloudflare R2 access key ID.")
    parser.add_argument("--r2-secret-key", help="Cloudflare R2 secret access key.")
    parser.add_argument("--r2-config", help="Optional JSON file with endpoint/bucket/access_key/secret_key.")
    parser.add_argument("--check-log", action="store_true", help="Summarize latest.log errors/warnings vs baseline.")
    parser.add_argument("--strict-log", action="store_true", help="Fail --check-log if FATAL or registry errors > 0.")
    parser.add_argument("--log-file", help="Override latest.log path.")
    args = parser.parse_args()

    client_root = Path(args.client_root)
    mods_dir = Path(args.mods_dir) if args.mods_dir else (client_root / "game" / "mods")
    log_file = Path(args.log_file) if args.log_file else (client_root / "game" / "logs" / "latest.log")

    overall_ok = True

    # 1. Live mods/ integrity
    mods_ok, jars, mod_errs = check_live_mods(mods_dir, args.expected_count)
    if mods_ok:
        print(f"PASS live mods/: {len(jars)}/{args.expected_count} valid unsigned jars, 0 duplicate outer modIds")
    else:
        overall_ok = False
        print(f"FAIL live mods/: {len(mod_errs)} error(s)")
        for e in mod_errs:
            print(f"  - {e}")

    # 2. Audit markdown coverage
    audit_ok, audit_msg = check_audit_markdown(Path(args.audit_file), jars, args.require_audit)
    print(audit_msg)
    if not audit_ok:
        overall_ok = False

    # 3. Canonical repo & compat checks
    if not args.mods_only:
        commands: list[tuple[str, list[str]]] = [
            ("port/tools/jar_patches.py check", [sys.executable, str(REPO_ROOT / "port" / "tools" / "jar_patches.py"), "check"]),
            ("scripts/ci_checks.py", [sys.executable, str(REPO_ROOT / "scripts" / "ci_checks.py")]),
            ("scripts/ci_coverage.py --list", [sys.executable, str(REPO_ROOT / "scripts" / "ci_coverage.py"), "--list"]),
            ("scripts/agents.py validate", [sys.executable, str(REPO_ROOT / "scripts" / "agents.py"), "validate"]),
        ]
        if args.with_unit_tests:
            commands.extend([
                ("unittest test_agents.py", [sys.executable, "-m", "unittest", "discover", "-s", "scripts", "-p", "test_agents.py"]),
                ("unittest test_ci.py", [sys.executable, "-m", "unittest", "discover", "-s", "scripts", "-p", "test_ci.py"]),
            ])

        for label, cmd in commands:
            ok, msg = run_repo_command(label, cmd, REPO_ROOT)
            print(msg)
            if not ok:
                overall_ok = False

    # 4. Optional --check-sync
    if args.check_sync:
        with ThreadPoolExecutor(max_workers=min(DEFAULT_IO_WORKERS, max(1, len(jars)))) as pool:
            live_sha = dict(zip((jp.name for jp in jars), pool.map(file_hashes, jars)))
        mirror_dir = Path(args.mirror_dir) if args.mirror_dir else default_mirror_dir()
        m_ok, m_errs, m_sum = check_mirror_sync(mirror_dir, live_sha, args.expected_count)
        print(m_sum)
        for e in m_errs:
            print(f"  - {e}")
        if not m_ok:
            overall_ok = False

        if not args.skip_r2:
            r_ok, r_errs, r_sum = check_r2_sync(args, live_sha, args.expected_count)
            print(r_sum)
            for e in r_errs:
                print(f"  - {e}")
            if not r_ok:
                overall_ok = False

    # 5. Optional --check-log
    if args.check_log:
        l_ok, l_lines = summarize_latest_log(log_file, args.strict_log)
        for line in l_lines:
            print(line)
        if not l_ok:
            overall_ok = False

    print(f"OVERALL: {'PASS' if overall_ok else 'FAIL'}")
    return 0 if overall_ok else 1


if __name__ == "__main__":
    sys.exit(main())
