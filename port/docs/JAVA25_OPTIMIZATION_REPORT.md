# OalgoCraft MC 26.4 — Java 25 Optimization & Bug-Hunt Report (All 35/35 JARs)

Complete bytecode optimization and MC 26.4 / NeoForge 26.4 safety audit across all **35/35** custom modpack JARs (33 fused suites + 2 core physics/aeronautics JARs), targeting Java 25 (`class major <= 69`) via the shared OW2 ASM 9.11 lazy-helper engine [`port/tools/j25_opt_core.py`](../tools/j25_opt_core.py).

## Architecture & Runtime-Verified Safety Invariants (`j25_opt_core.py`)
1. **Strict `COMPUTE_MAXS` Only (Zero `COMPUTE_FRAMES`):** Preserves 100% of original `StackMapTable` frames on all existing methods, eliminating off-classpath `getCommonSuperClass` `VerifyError` regressions (e.g., `DeepLearnerMenu.<init>`).
2. **Zero `<clinit>` Side Effects (Lazy 8-Instruction Synthetic Helper):** Both escape-analyzed `Enum.values()` caching (`$j25$get$N()`) and constant `Pattern.compile()` hoisting (`$j25$pat$N()`) initialize lazily on first call with an explicit `F_SAME1` StackMapTable frame, eliminating `<clinit>` ordering `NullPointerException`s, circular static-init deadlocks, and eager client-class loading on dedicated servers.
3. **`Math.random()` -> `ThreadLocalRandom.current().nextDouble()`:** Eliminates global `Random` CAS contention on hot tick/render/worldgen paths with identical `() -> D` stack signature.
4. **Local Non-Escaping `StringBuffer` -> `StringBuilder`:** Eliminates unnecessary monitor synchronization with exact `FrameNode` updates.
5. **Self-Verification & Idempotency:** Every modified class is checked with OW2 ASM 9.11 `CheckClassAdapter` + `BasicVerifier` (`0` rejected across all 33 code JARs), and every script satisfies `--apply` -> `--check` (`RC=0`) -> 2nd `--apply` (`0` changes).

## Summary Across All 6 Waves (35/35 JARs)

| Wave | Scope | JARs | Scripts | Status |
| :--- | :--- | ---: | ---: | :--- |
| Wave 1 | Sable, Create Aeronautics, Aero-Sable-Addons, Create Core/Addons/Overrides/Kotlin | 7 | 4 | Verified + Merged |
| Wave 2 | AE2, Mekanism, EnderIO, ImmersiveEngineering, Titanium, ProductiveBees, KotlinAddons | 7 | 4 | Verified + Merged |
| Wave 3 | Biomes-R5, Worldgen, MobOverhaul-R5, Quark | 4 | 4 | Verified + Merged |
| Wave 4 | TaCZ, ImmersiveVehicles, Combat-Weapons-R5, Security | 4 | 4 | Verified |
| Wave 5 | FarmersDelight, RefurbishedFurniture, Decor-Furniture-R5, Macaws | 4 | 4 | Verified |
| Wave 6 | QoL-Bundle, ClientQoL, Darkhax, FTB, Fuzs, Curios, JEI, C1/R5 LowCode Compat (411 entries) | 9 | 4 | Verified |
| **Total** | **All 33 Fused Suites + 2 Core Physics/Aero JARs** | **35** | **24 + core** | **0 errors / 0 regressions** |

## Live Verification Results (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25)
- **Bytecode & Suite Integrity:** `33 suites, 531 unique modIds, 0 duplicates, maxMajor <= 69`, `0` `BasicVerifier` rejections, `--check` `RC=0` across all `35/35` JARs.
- **Live Dedicated Server Boot (Java 25, all 34 server-compatible J25 JARs + `oalgocraft-core`):**
  - `Done (20.755s)! For help, type "help"`
  - `ERRORS = 0`, `FATAL = 0`, `VerifyError = 0`, `ExceptionInInitializerError = 0`, `NoClassDefFoundError = 0`, clean shutdown (`REM_JAVA = 0`).
