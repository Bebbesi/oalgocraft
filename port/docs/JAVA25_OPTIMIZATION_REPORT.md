# OalgoCraft MC 26.4 — Java 25 Optimization & Bug-Hunt Report

Comprehensive bytecode optimization and MC 26.4 / NeoForge 26.4 safety audit across all 35 custom modpack JARs (33 fused suites + 2 core physics/aeronautics JARs), targeting Java 25 (`class major <= 69`) using OW2 ASM 9.11 (`COMPUTE_FRAMES` + `CheckClassAdapter` + `check_jar_links.py`).

## Optimization Passes Applied
1. **Escape-analyzed `Enum.values()` caching:** Eliminates per-tick/per-frame array cloning by caching read-only `Enum.values()` calls into `private static final` fields (or reusing `$VALUES` for self-enums), skipping `@Mixin`, interfaces, annotations, Kotlin `EnumEntries`, and any escaping/mutated array references.
2. **Constant `Pattern.compile()` hoisting:** Hoists repeated constant-literal `Pattern.compile(String)` calls in non-`<clinit>` methods into `private static final Pattern` fields.
3. **`Math.random()` -> `ThreadLocalRandom.current().nextDouble()`:** Eliminates global `Random` CAS contention on multi-threaded tick/render/worldgen hot paths.
4. **Local non-escaping `StringBuffer` -> `StringBuilder`:** Eliminates unnecessary monitor synchronization on thread-local string building.
5. **MC 26.4 / NeoForge 26.4 link & verifier audit:** Every modified class is verified with OW2 ASM 9.11 `CheckClassAdapter` + `BasicVerifier` and diffed via `port/tools/check_jar_links.py` (`0` new link or frame problems).

---

## Wave 1 — Create, Sable & Aeronautics Core (7/35 JARs)

| Slice Script | Target JAR(s) | Classes Scanned | Classes Patched | `Enum.values()` Cached | `Pattern` Hoisted | `ThreadLocalRandom` | `StringBuilder` | `check_jar_links` |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| `patch_j25_w1_aero_sable_26_4.py` | `sable-neoforge-26.4-2.0.7.jar`, `create-aeronautics-bundled-26.4-1.3.2.jar`, `Aero-Sable-Addons-Suite-26.4.jar` | 9,447 | 125 | 208 | 1 | 14 | 2 | 0 new problems |
| `patch_j25_w1_create_core_26_4.py` | `Create-Suite-26.4.jar` | 12,338 | 145 | 195 | 2 | 20 | 0 | 0 new problems |
| `patch_j25_w1_create_addons_26_4.py` | `Create-C1-Addons-Suite-26.4.jar` | 10,259 | 249 | 338 | 0 | 11 | 0 | 0 new problems |
| `patch_j25_w1_create_overrides_kt_26_4.py` | `Create-C1-Overrides-Suite-26.4.jar`, `Create-Kotlin-C1-Suite-26.4.jar` | 1,648 | 12 | 16 | 0 | 1 | 0 | 0 new problems |
| **Wave 1 Total** | **7 JARs** | **33,692** | **531** | **757** | **3** | **46** | **2** | **0 regressions** |
