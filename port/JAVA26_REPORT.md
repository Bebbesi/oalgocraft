# Java 25 LTS vs Java 26+ & Project Leyden AOT Report (MC 26.4 / `v1.0.22`)

**Platform:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, `asm-9.11`, `sponge-mixin-0.17.5+mixin.0.8.7`
**Production Runtime (`v1.0.22`):** **Eclipse Temurin JDK 25 LTS (`25.0.5.1+2-LTS`)** with **`-XX:AOTMode=off`**
**Evaluated Feature JDK:** Eclipse Temurin `26.0.2.1+1` (portable `_build/jdk26`)

---

## 1. Production Standard (`v1.0.22`): Java 25 LTS + `-XX:AOTMode=off`

Following full 539-modpack testing across 4 client hardware profiles and the live dedicated server, OalgoCraft `v1.0.22` standardizes on **Eclipse Temurin Java 25 LTS (`25.0.5.1+2-LTS`)** with **`-XX:AOTMode=off`** (both `OalgoCraft-Setup.exe` and `OalgoCraft.Server.exe` pass `-XX:AOTMode=off` automatically on Java 25+, keeping `.oalgo-aot/` and `cache/aot/` empty by default).

### Why JDK 26 and Project Leyden AOT Were Retired for Production on NeoForge 26.4

Although early 81-jar server prototypes booted cleanly on JDK 26 + AOT (`Section 4`), scaling to the full 539-modpack revealed three HotSpot / ecosystem blockers that make **Java 25 LTS + `-XX:AOTMode=off` + G1GC (without Compact Object Headers)** strictly superior for production stability:

1. **Project Leyden AOT + Dynamic Class Unloading C2 `SIGSEGV` (`JDK-8397398`):**
   - NeoForge 26.4's dynamic module/classloader lifecycle and mod-generated proxy/KubeJS/Rhino classes trigger `JDK-8397398` C2 crashes under JEP 515 AOT training/replay (`AOTRecordTraining` / `AOTReplayTraining`) and destabilize long-running dedicated servers.
   - Additionally, `AOTMode=record` / `-XX:AOTCacheOutput=` hangs during HotSpot JDK 25/26 bootstrap whenever any classpath JAR has an oversized `META-INF/MANIFEST.MF` (`> 64 KiB`) or combines with JFR (`-XX:StartFlightRecording`, triggering a JDK 26 `G1PauseRemark` crash).
   - **Resolution:** Both client (`launcher/Services/AotCacheService.cs`) and server (`serverlauncher/Services/AotCacheService.cs`, `scripts/jvm_flags.py`) explicitly pass **`-XX:AOTMode=off`** on Java 25+. Project Leyden AOT remains strictly opt-in for isolated experiments (`OALGO_ENABLE_AOT=1`, with `-XX:-AOTRecordTraining -XX:-AOTReplayTraining` and a 64 KiB manifest guard).
2. **`-XX:+UseCompactObjectHeaders` (JEP 519) G1GC `nKlass` Segfault on Temurin 25:**
   - Under heavy modded heap load on Temurin `25.0.5.1+2-LTS`, enabling `-XX:+UseCompactObjectHeaders` with **G1GC** triggers an intermittent concurrent-mark `nKlass` segfault.
   - **Resolution:** `-XX:+UseCompactObjectHeaders` is **disabled on G1GC** across client, server, and `scripts/jvm_flags.py`, and enabled **only** when the user explicitly selects **ZGC** or **Shenandoah**.
3. **SpongeMixin Compatibility & Higher Baseline Memory on JDK 26:**
   - `sponge-mixin-0.17.5+mixin.0.8.7` (`MixinEnvironment$CompatibilityLevel`) caps at **`JAVA_25` (major class version `69`)** — it does not define `JAVA_26` (`70`). Compiling mods with `--release 26` is unsafe until upstream SpongeMixin adds `JAVA_26`.
   - In controlled G1 benchmarks (`Section 4`), JDK 25 LTS used **~1.07 GB less Working Set** at boot (`2,110 MB` vs `3,184 MB` on JDK 26) and carries multi-year LTS security/stability support.

---

## 2. JVM Flag Comparison (JDK 25 LTS vs JDK 26)

| Flag | JDK 25 (`25.0.5.1+2-LTS`) | JDK 26 (`26.0.2.1+1`) | Production Policy (`v1.0.22`) |
|---|---|---|---|
| `-XX:AOTMode=off` | OK (`product`) | OK (`product`) | **Always passed on Java 25+** (client & server) |
| `-XX:+UseG1GC` | OK (`product`, default) | OK (`product`, default) | **Default collector** (tuned `#361` profile) |
| `-XX:+UseCompactObjectHeaders` | OK (`product`) | OK (`product`) | **OFF on G1** (Temurin 25 G1 `nKlass` segfault); **ON for ZGC / Shenandoah only** |
| `-XX:+UseZGC` | OK (`product`, generational) | OK (`product`, generational) | Optional client/server profile (`-XX:ZUncommitDelay=30`) |
| `-XX:+ZGenerational` | WARN (removed in JDK 24) | **FAIL** (`Unrecognized VM option`) | **Never pass on JDK 24+** |
| `-XX:+UseStringDeduplication` | OK (`product`) | OK (`product`) | **Enabled** (client & server) |
| `-XX:+DisableExplicitGC` | OK (`product`) | OK (`product`) | **Enabled** (client & server) |
| `-XX:AOTCacheOutput` / `-XX:AOTCache` | OK (`product`) | OK (`product`) | **Opt-in only** (`OALGO_ENABLE_AOT=1`); disabled in production |
| `-XX:+AOTCacheParallelRelocation` | — | Diagnostic (JDK 26+) | Unused in production |
| `--enable-native-access=ALL-UNNAMED` | OK | OK | **Enabled** (suppresses `oshi-core-ffm` FFM warning) |

---

## 3. ASM / Mixin Bytecode Compatibility

Direct inspection of NeoForge `26.4.0.32-beta` server libraries:
- **`asm-9.11` (`org.objectweb.asm.Opcodes`)**: defines `V24`, `V25`, `V26` (`70`), `V27` (`71`), and `V28` (`72`).
- **`sponge-mixin-0.17.5+mixin.0.8.7` (`MixinEnvironment$CompatibilityLevel`)**: tops out at **`JAVA_25` (`69`)** (`JAVA_26` is absent).
- **Conclusion:** Target Java **25** (`--release 25`, class version `69`) for all `oalgocraft-core`, `oalgocraft-client`, and ported mod builds.

---

## 4. Historical Early-Port Benchmark (81-Jar Prototype, JDK 25 vs JDK 26)

*Recorded on 2026-12-14 in an isolated prototype server (`_build/port-26-runtime/server_java26_bench`, `-Xms1G -Xmx6G`, 81 early-port jars before scaling to the 539-modpack).*

- **Portable JDK 26 package verified:** `OpenJDK26U-jdk_x64_windows_hotspot_26.0.2.1_1.zip` (`144,393,579 B`, SHA-256 `cf914bf4cc6bf9cedcabec216165bafd10331c5b4d4f2e424b55f6a2e68a1cf5`, Adoptium `Temurin-26.0.2.1+1`, extracted locally under git-ignored `_build/jdk26`).

| Run | JDK | Configuration | Wall to `Done` | MC `Done` | Total | WS at `Done` | Peak WS | Private Mem | AOT Cache | Exit |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `jdk25_warmup` | 25.0.5.1 | G1GC + COH (world gen) | 113.79 s | 30.846 s | 129.39 s | 2,054.4 MB | 2,053.9 MB | 2,171.7 MB | — | 0 |
| `jdk25_g1_coh` | 25.0.5.1 | G1GC + COH | 117.67 s | 5.944 s | 121.47 s | 2,110.3 MB | 2,638.2 MB | 2,263.9 MB | — | 0 |
| `jdk26_g1_coh` | 26.0.2.1 | G1GC + COH | 84.88 s | 1.863 s | 88.78 s | 3,183.9 MB | 3,219.1 MB | 3,535.9 MB | — | 0 |
| `jdk26_g1_coh_aot_train` | 26.0.2.1 | G1GC + COH + `-XX:AOTCacheOutput` | 123.04 s | 7.950 s | 150.60 s | 3,157.6 MB | 3,197.7 MB | 3,485.5 MB | 171.6 MB | 0 |
| `jdk26_g1_coh_aot_run` | 26.0.2.1 | G1GC + COH + `-XX:AOTCache` | 67.05 s | 1.478 s | 70.97 s | 3,250.4 MB | 3,295.8 MB | 3,560.6 MB | 171.6 MB | 0 |
| `jdk26_zgc_coh` | 26.0.2.1 | ZGC (Gen) + COH | 66.90 s | 1.747 s | 71.00 s | 6,041.5 MB | 6,094.6 MB | 486.3 MB\* | — | 0 |

*\*On Windows, ZGC maps the heap (`-Xmx6G`) via shared virtual memory, so `WorkingSet64` shows ~6.0 GB while `PrivateMemorySize64` reflects non-heap/metadata only. Note: Concurrent Gradle builds ran on the same machine during this early 81-jar test, adding wall-clock variance.*

### Key Takeaways From Scaling 81 Jars -> Full 539-Modpack (`v1.0.22`)

- While the 81-jar JDK 26 AOT run cut wall-clock boot by ~21% in isolation, full-pack Wave 2 optimizations (`#354`–`#389`) and `v5` 30-suite fusion (`#369`) delivered **-21% to -42.6% faster client boot**, **`Done (9.876s)!` (`58.1s` wall) on the live 120-JAR dedicated server**, and **-1.0 to -1.3 GiB RAM savings** directly on **Java 25 LTS with `-XX:AOTMode=off`** — with **zero C2/AOT/nKlass crashes**.

---

## 5. Dev Helper Script: [port/platform/run-server.ps1](platform/run-server.ps1)

`port/platform/run-server.ps1` retains optional switches for isolated JDK/collector experiments (`-JdkDir`, `-ServerDir`, `-AotCache`, `-AotTrain`, `-UseZGC`, `-EnableNativeAccess`) while defaulting to the repository's Java 25 LTS installation (`_build/jdk25`) and production-safe flags.

For the active `v1.0.22` JVM flag profiles and hardware benchmarks, see [documentation/PERFORMANCE.md](../documentation/PERFORMANCE.md) and [documentation/SERVER.md](../documentation/SERVER.md).
