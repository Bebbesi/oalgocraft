# LatexCraft Omega — 4-PC Distributed Cluster Execution Plan

**Target Platform:** Minecraft `26.4` · NeoForge `26.4.0.32-beta` · Eclipse Temurin JDK `25.0.5.1+2-LTS` · Gradle `9.9.4`  
**Orchestrator:** [`../tools/cluster_dispatch.py`](../tools/cluster_dispatch.py)  
**Remote Worktree Root:** `C:\lc_omega_work\port\mods-src\latexcraft` (local worktree used directly on `kay`)

---

## 1. Host Matrix & Verified Toolchain Status

All four approved cluster nodes are verified with **Eclipse Temurin JDK 25 (`25.0.5.1+2-LTS`, `javac 25.0.5.1`)**, **Gradle `9.9.4`**, **Python `3.14` (`Pillow` + `NumPy`)**, and **Git**.

| Host | Transport | CPU / Threads | RAM (Total / Probed Free) | C: Free | JDK 25 Home (`OALGO_JDK25`) | Gradle `9.9.4` & Cache | Python `3.14` + `PIL`/`NumPy` | Git | Role |
|---|---|---|---:|---:|---|---|---|---|---|
| **`kay`** | Local | AMD Ryzen 9 7950X3D · `32T` | `63.15 GB` / `~39.7 GB` | `~105 GB` | `C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot` | `9.9.4` (**WARM**) | `3.14.8` (`PIL`+`NumPy` OK) | `2.55.0` | Primary heavy build (`compileJava`, `jar`, full verification) |
| **`nerv`** | OpenSSH (`nerv`) | Intel Core i7-7700K · `8T` | `31.93 GB` / `~23.1 GB` | `~264 GB` | `C:\jdk-25` (`JAVA_HOME` + `OALGO_JDK25` + `PATH` configured) | `9.9.4` (**WARM**) | `3.14.7` (`PIL`+`NumPy` OK) | `2.56.1` | Parallel JUnit test runner (`test`) & secondary build |
| **`flyinguwu`** | OpenSSH (`flyinguwu`) | Intel Core i7-7700HQ · `8T` | `15.96 GB` / `~10.9 GB` | `~180 GB` | `C:\Program Files\Eclipse Adoptium\jdk-25.0.5.1+2` (freshly installed) | `C:\Gradle\gradle-9.9.4` (COLD until 1st build) | `3.14.10` (`PIL`+`NumPy` OK) | `2.56.0` | Parallel asset/texture QA & overflow Gradle builds |
| **`drake666`** | OpenSSH (`drake666`) | AMD Ryzen 7 9700X · `16T` | `31.12 GB` / `~9–18.5 GB`* | `~60 GB` | `C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot` (`OALGO_JDK25` User env; Machine `JAVA_HOME` untouched) | `9.9.4` (**WARM**) | `3.14.10` (`PIL`+`NumPy` OK) | `2.56.1` | Guarded burst verify & lightweight asset shards |

\* On **`drake666`**, free RAM drops to `~9 GB` whenever the live OalgoCraft dedicated MC server (`OalgoCraft.Server`, port `25565`) is running. The dispatcher probes live free RAM before every run and enforces the live-server safety gate automatically.

### Environment Setup Notes
- **`nerv`:** Existing full Temurin JDK 25 at `C:\jdk-25` (`javac 25.0.5.1`) was wired into Machine/User `JAVA_HOME`, `OALGO_JDK25`, front of Machine `PATH`, and User `GRADLE_HOME` (pointing to cached `gradle-9.9.4`).
- **`flyinguwu`:** Official Eclipse Adoptium Temurin JDK `25.0.5.1+2-LTS` was installed under `C:\Program Files\Eclipse Adoptium\jdk-25.0.5.1+2`, configured in Machine/User `JAVA_HOME`, `OALGO_JDK25`, and Machine `PATH`; Gradle `9.9.4` was installed at `C:\Gradle\gradle-9.9.4` (`GRADLE_HOME`); `Pillow` was installed into Python `3.14`.
- **`drake666`:** Machine `JAVA_HOME` (`jdk-21.0.10.7-hotspot`) was deliberately left untouched; User `OALGO_JDK25` and `GRADLE_HOME` were set so `gw.cmd` automatically selects Temurin JDK `25.0.5.1+2-LTS` and Gradle `9.9.4` without impacting other services.

---

## 2. Optimal Safe JVM / Gradle RAM & Worker Allocations

Every Gradle launch passes `--no-daemon --max-workers=<W> "-Dorg.gradle.jvmargs=-Xmx<X>G -XX:AOTMode=off"` without mutating tracked [`../gradle.properties`](../gradle.properties). Consistent with MC 26.4 / Java 25 invariants, `-XX:AOTMode=off` is always set and `-XX:+UseCompactObjectHeaders` is never enabled on G1GC.

| Host | Static Cap | OS/Tool Reserve | Min Free Floor | Dynamic Formula (`floor`) | Target Allocation (Typical Free RAM) | `--max-workers` | Guard Policy |
|---|---:|---:|---:|---|---:|---:|---|
| **`kay`** | `-Xmx24G` | `12.0 GB` | `8.0 GB` | `clamp(floor(free - 12), 2, 24)` | **`-Xmx24G`** (at `~39.7 GB` free -> `15.7 GB` headroom for IDE/Blender/Painter) | `16` | Normal |
| **`nerv`** | `-Xmx16G` | `6.0 GB` | `6.0 GB` | `clamp(floor(free - 6), 2, 16)` | **`-Xmx16G`** (at `~23.1 GB` free -> `7.1 GB` headroom) | `6` | Normal |
| **`flyinguwu`** | `-Xmx8G` | `2.5 GB` | `4.0 GB` | `clamp(floor(free - 2.5), 2, 8)` | **`-Xmx8G`** (at `~10.9 GB` free -> `2.9 GB` headroom) | `4` | Normal |
| **`drake666`** | **`-Xmx4G`** | `4.0 GB` | **`> 6.0 GB`** | `clamp(floor(free - 4), 2, 4)` **IFF `free > 6.0`** | **`-Xmx4G` max** (auto-skipped if `free <= 6.0 GB`) | `2` (live server) / `4` (idle) | **LIVE-SERVER GUARD** |

---

## 3. Non-Negotiable Safety Guardrails

1. **Host Blocklist:** `asus-rog` (plus `asus`, `casper`, `aegis`, `acer`) is hard-blocked in `FORBIDDEN_HOSTS` inside [`../tools/cluster_dispatch.py`](../tools/cluster_dispatch.py). Any attempt to target it fails immediately before opening SSH.
2. **Live Server Protection (`drake666`):** The dispatcher NEVER stops, kills, or modifies `OalgoCraft.Server` or any unrelated Java process. Before any Gradle dispatch on `drake666`, it probes `Win32_OperatingSystem.FreePhysicalMemory`, port `25565`, and `OalgoCraft.Server`; if `free_gb <= 6.0`, `drake666` is cleanly skipped (`skipped=True`) so the live server keeps full memory headroom.
3. **Windows PowerShell 5.1 & OpenSSH Transport Safety:**
   - All remote PowerShell invocations use `powershell -NoProfile -OutputFormat Text -EncodedCommand <utf16le-b64>` with an explicit length ceiling (`< 5800` chars, safely below `cmd.exe`'s `8191`-char limit).
   - Subprocess calls NEVER pass `text=True`; raw `bytes` are captured and decoded with `.decode("cp850", errors="replace")` to prevent OEM byte `0x83` `UnicodeDecodeError`.
   - Remote inline Python uses `py -3.14 -c "import base64; exec(base64.b64decode('...'))"` (immune to `cmd.exe` quote/pipe interception) and binary payloads stream over `stdin`.

---

## 4. Worktree Delta Sync Design (`C:\lc_omega_work`)

- **Synced Repo Subtrees (mirrored 1:1 under `C:\lc_omega_work\`):**
  - `port/mods-src/latexcraft` (mod sources, assets, tests, tools; excludes `build/`, `.gradle/`, `run/`, `.git/`, `__pycache__/`)
  - `shaders` (Bliss Vulkan shader pack — required by `LatexDimensionFxAndShadersTest`, `BlissDimensionSpirvSafetyTest`, `ShadersDimV3Test`)
  - `config/cristellib` (including `config/cristellib/latexcraft` plus cross-mod salt configs — required by `StructureNbtIntegrityTest` & `CristelLibStructureParityTest`)
  - `kubejs/data/latexcraft` (KubeJS dimension ore/recipe overrides — required by `VanillaDimOresAuditTest`)
- **Delta Protocol (Manifest v2):**
  1. Computes exact repo-relative `[sha256, size]` manifest locally across all 4 subtrees.
  2. Fetches remote `C:\lc_omega_work\.lc_sync_manifest.json` from `nerv`, `flyinguwu`, and `drake666` in parallel (seamlessly upgrades v1 manifests without re-sending unchanged mod files).
  3. Packs ONLY added/modified files plus a deletion list into an in-memory `tar.gz` (`compresslevel=3`) and streams it over SSH `stdin`.
  4. Remote Python extracts updated files under `C:\lc_omega_work\`, removes deleted paths, and atomically replaces `.lc_sync_manifest.json`.
- After initial seeding, incremental syncs transfer only edited files in `< 2 s`.

---

## 5. Distributed Execution Playbooks

Run all commands from `port/mods-src/latexcraft`:

```powershell
# 1. Live 4-PC health, JDK 25, Gradle 9.9.4 & safe RAM probe
py -3.14 tools\cluster_dispatch.py probe

# 2. Fast dry-run smoke test across all 4 hosts
py -3.14 tools\cluster_dispatch.py smoke

# 3. Sync worktree delta to remote hosts (add --dry-run to preview delta)
py -3.14 tools\cluster_dispatch.py sync --hosts nerv,flyinguwu,drake666

# 4. Distributed Gradle compileJava / test / jar (auto-syncs delta unless --no-sync)
py -3.14 tools\cluster_dispatch.py gradle compileJava --hosts kay,nerv
py -3.14 tools\cluster_dispatch.py gradle test --hosts nerv
py -3.14 tools\cluster_dispatch.py gradle compileJava test jar --hosts kay,nerv

# 5. Full 4-PC fan-out pipeline (kay=compileJava+jar, nerv=test, flyinguwu+drake666=sharded asset QA)
py -3.14 tools\cluster_dispatch.py pipeline --hosts all

# 6. Parallel sharded asset / texture / JSON verification across all 4 PCs simultaneously
py -3.14 tools\cluster_dispatch.py check --mode assets --hosts all
py -3.14 tools\cluster_dispatch.py check --mode textures --hosts all
py -3.14 tools\cluster_dispatch.py check --mode json --hosts all
```

### Log Collection & Exit Codes
- Every execution writes full stdout + stderr per host to `build/cluster_logs/<YYYYMMDD_HHMMSS>_<host>_<action>.log`.
- Add `--json` to any subcommand for machine-readable structured results (`exit_code`, `elapsed_s`, `log_path`, `metadata`, `errors`).
- Process exit code is `0` iff all participating (non-guard-skipped) hosts return `0`.

---

## 6. Verified Live Smoke, Delta-Sync & 4-PC Parallel QA Results

All validations below were executed live without disturbing `drake666` or contacting `asus-rog`:

1. **4-PC Dry-Run Smoke Test (`py -3.14 tools\cluster_dispatch.py smoke`) — `PASS (4/4 hosts ready)` in `6.759 s`, `exit=0`:**
   - All 4 hosts (`kay`, `nerv`, `flyinguwu`, `drake666`) returned Temurin JDK `25.0.5.1+2-LTS` (`javac 25.0.5.1`), Gradle `9.9.4`, Python `3.14` + `Pillow` + `NumPy`, Git, valid RAM allocations (`-Xmx20G..24G` dynamic on `kay`, `-Xmx16G` on `nerv`, `-Xmx8G` on `flyinguwu`, `-Xmx4G` guarded on `drake666`), and `rc=0` on parallel Python+Pillow roundtrips (`0.202 s`–`0.715 s`).
2. **Real Delta Sync to `C:\lc_omega_work` (`py -3.14 tools\cluster_dispatch.py sync --hosts nerv,flyinguwu,drake666`) — `exit=0`:**
   - Initial full sync (`6,851` files, `54.13 MB` gzipped / `81.66 MB` raw): `drake666` `10.48 s`, `nerv` `12.35 s`, `flyinguwu` `13.29 s`.
   - Incremental delta sync (`7` live-modified files): `drake666` `1.24 s`, `flyinguwu` `1.76 s`, `nerv` `2.19 s`.
3. **Real Simultaneous 4-PC Asset Verification (`py -3.14 tools\cluster_dispatch.py check --mode assets --hosts all --no-sync`) — `exit=0`:**
   - `5,705` assets (PNG/JSON/mcmeta/OGG/NBT/FBX) verified in **`3.44 s` wall clock**, **`0` errors**:
     - `kay`: `2,284` files (`0.484 s`, `rc=0`)
     - `nerv`: `1,141` files (`0.765 s`, `rc=0`)
     - `flyinguwu`: `1,140` files (`0.857 s`, `rc=0`)
     - `drake666`: `1,140` files (`3.444 s`, `rc=0`)
4. **4-PC Pipeline Dry-Run (`pipeline --hosts all --dry-run`) & Guard Unit Assertions — `PASS`, `exit=0`:**
   - Confirmed `asus-rog`/`asus`/`casper`/`aegis` hard-blocked (`ValueError`), `drake666` Gradle strictly blocked when `free_gb <= 6.0 GB` and hard-capped at `-Xmx4G` (`--max-workers=2` with live MC server / `4` idle), and encoded PowerShell probe command (`5,636` chars) safely under `MAX_ENCODED_CMD_LEN = 5800`.
