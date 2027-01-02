# LatexCraft Omega — Distributed Multi-Host Build & QA Plan

**Target Platform:** Minecraft `26.4` · NeoForge `26.4.0.32-beta` · Eclipse Temurin JDK `25` LTS · Gradle `9.9.4`  
**Orchestrator:** [`../tools/cluster_dispatch.py`](../tools/cluster_dispatch.py)  
**Configuration:** Provide host topology via `LC_CLUSTER_CONFIG` (JSON path) or a gitignored local file `tools/.cluster_hosts.local.json`, and optional remote root via `LC_REMOTE_WORK`.

---

## 1. Host Role Matrix (Generic Topology)

All participating nodes require **Eclipse Temurin JDK 25 LTS**, **Gradle 9.9.4**, **Python 3.14 (`Pillow` + `NumPy`)**, and **Git**.

| Node Role | Transport | Recommended RAM Cap | OS Reserve | Min Free Floor | `--max-workers` | Guard Policy |
|---|---|---:|---:|---:|---:|---|
| **`primary`** (`local`) | Local | `-Xmx24G` | `12.0 GB` | `8.0 GB` | `16` | Normal (`compileJava`, `jar`, full verification) |
| **`secondary`** (`ssh`) | OpenSSH | `-Xmx16G` | `6.0 GB` | `6.0 GB` | `6` | Normal (parallel JUnit `test` runner & build) |
| **`worker-qa`** (`ssh`) | OpenSSH | `-Xmx8G` | `2.5 GB` | `4.0 GB` | `4` | Normal (parallel sharded asset/texture QA) |
| **`burst-guarded`** (`ssh`) | OpenSSH | `-Xmx4G` | `4.0 GB` | `> 6.0 GB` | `2`–`4` | **LIVE-SERVER GUARD** (auto-skipped if free RAM `<= 6.0 GB`) |

---

## 2. Safe JVM / Gradle Allocation Policy

Every Gradle launch passes `--no-daemon --max-workers=<W> "-Dorg.gradle.jvmargs=-Xmx<X>G -XX:AOTMode=off"` without mutating tracked [`../gradle.properties`](../gradle.properties). Consistent with MC 26.4 / Java 25 invariants, `-XX:AOTMode=off` is always set and `-XX:+UseCompactObjectHeaders` is never enabled on G1GC.

- **Dynamic Allocation Formula:** `clamp(floor(free_gb - ram_reserve_gb), 2, ram_cap_gb)` (only when `free_gb >= min_free_gb`, and strictly `free_gb > min_free_gb` on guarded server hosts).

---

## 3. Safety Guardrails

1. **Host Blocklist:** Any host listed in `forbidden_hosts` (config JSON) or `LC_FORBIDDEN_HOSTS` (comma-separated env var) fails immediately before opening SSH.
2. **Live Server Protection:** The dispatcher never stops, kills, or modifies any running dedicated Minecraft server process. On hosts with `live_server_guard: true`, it probes `Win32_OperatingSystem.FreePhysicalMemory`, port `25565`, and active server processes before launching Gradle; if free RAM is at or below the floor, Gradle is skipped cleanly (`skipped=True`).
3. **Windows PowerShell 5.1 & OpenSSH Transport Safety:**
   - All remote PowerShell invocations use `powershell -NoProfile -OutputFormat Text -EncodedCommand <utf16le-b64>` with an explicit length ceiling (`< 5800` chars, safely below `cmd.exe`'s `8191`-char limit).
   - Subprocess calls capture raw `bytes` and decode with `.decode("cp850", errors="replace")` (never `text=True`) to avoid OEM codepage `UnicodeDecodeError`.
   - Remote inline Python uses `py -3.14 -c "import base64; exec(base64.b64decode('...'))"` and streams binary archives over `stdin`.

---

## 4. Worktree Delta Sync Design

- **Synced Repo Subtrees (mirrored 1:1 under each remote host's `work_dir` / `$LC_REMOTE_WORK`):**
  - `port/mods-src/latexcraft` (mod sources, assets, tests, tools; excludes `build/`, `.gradle/`, `run/`, `.git/`, `__pycache__/`)
  - `shaders` (Bliss Vulkan shader pack — required by shader/SPIR-V JUnit suites)
  - `config/cristellib` (structure placement/toggle configs — required by CristelLib parity tests)
  - `kubejs/data/latexcraft` (KubeJS dimension ore/recipe overrides — required by ore audit tests)
- **Delta Protocol (Manifest v2):**
  1. Computes exact repo-relative `[sha256, size]` manifest locally across all 4 subtrees.
  2. Fetches remote `.lc_sync_manifest.json` from remote nodes in parallel.
  3. Packs only added/modified files plus a deletion list into an in-memory `tar.gz` (`compresslevel=3`) and streams it over SSH `stdin`.
  4. Remote Python extracts updated files, removes deleted paths, and atomically replaces `.lc_sync_manifest.json`.

---

## 5. Distributed Execution Playbooks

Configure `LC_CLUSTER_CONFIG` (or `tools/.cluster_hosts.local.json`, gitignored) and run from `port/mods-src/latexcraft`:

```powershell
# 1. Live cluster health, JDK 25, Gradle 9.9.4 & safe RAM probe
py -3.14 tools\cluster_dispatch.py probe

# 2. Fast dry-run smoke test across configured hosts
py -3.14 tools\cluster_dispatch.py smoke

# 3. Sync worktree delta to remote hosts (add --dry-run to preview delta)
py -3.14 tools\cluster_dispatch.py sync --hosts all

# 4. Distributed Gradle compileJava / test / jar (auto-syncs delta unless --no-sync)
py -3.14 tools\cluster_dispatch.py gradle compileJava --hosts all
py -3.14 tools\cluster_dispatch.py gradle test --hosts secondary
py -3.14 tools\cluster_dispatch.py gradle compileJava test jar --hosts primary,secondary

# 5. Full fan-out pipeline (primary=compileJava+jar, secondary=test, remaining=sharded asset QA)
py -3.14 tools\cluster_dispatch.py pipeline --hosts all

# 6. Parallel sharded asset / texture / JSON verification across all hosts simultaneously
py -3.14 tools\cluster_dispatch.py check --mode assets --hosts all
py -3.14 tools\cluster_dispatch.py check --mode textures --hosts all
py -3.14 tools\cluster_dispatch.py check --mode json --hosts all
```

### Log Collection & Exit Codes
- Every execution writes full stdout + stderr per host to `build/cluster_logs/<YYYYMMDD_HHMMSS>_<host>_<action>.log`.
- Add `--json` to any subcommand for machine-readable structured results (`exit_code`, `elapsed_s`, `log_path`, `metadata`, `errors`).
- Process exit code is `0` iff all participating (non-guard-skipped) hosts return `0`.
