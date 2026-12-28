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

---

## Wave 2 — Tech, Logistics, Bees & Kotlin Suites (14/35 JARs cumulative)

| Slice Script | Target JAR(s) | Classes Scanned | Classes Patched | `Enum.values()` Cached | `Pattern` Hoisted | `ThreadLocalRandom` | `StringBuilder` | `check_jar_links` |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| `patch_j25_w2_ae2_26_4.py` | `AE2-Suite-26.4.jar` | 11,398 | 124 | 178 | 0 | 7 | 0 | 0 new problems |
| `patch_j25_w2_mek_eio_26_4.py` | `Mekanism-Suite-26.4.jar`, `EnderIO-Suite-26.4.jar` | 6,412 | 38 | 58 | 1 | 0 | 0 | 0 new problems |
| `patch_j25_w2_ie_titanium_26_4.py` | `ImmersiveEngineering-Suite-26.4.jar`, `Titanium-Suite-26.4.jar` | 5,001 | 128 | 180 | 1 | 25 | 1 | 0 new problems |
| `patch_j25_w2_bees_kotlin_26_4.py` | `ProductiveBees-Suite-26.4.jar`, `KotlinAddons-Suite-26.4.jar` | 3,455 | 6 | 2 | 0 | 7 | 0 | 0 new problems |
| **Wave 2 Total** | **7 JARs** | **26,266** | **296** | **418** | **2** | **39** | **1** | **0 regressions** |

---

## Wave 3 — Biomes, Worldgen, Mob Overhaul & Quark (18/35 JARs cumulative)

| Slice Script | Target JAR(s) | Classes Scanned | Classes Patched | `Enum.values()` Cached | `Pattern` Hoisted | `ThreadLocalRandom` | `StringBuilder` | `check_jar_links` |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| `patch_j25_w3_biomes_26_4.py` | `Biomes-R5-Suite-26.4.jar` | 1,583 | 35 | 30 | 0 | 16 | 0 | 0 new problems |
| `patch_j25_w3_worldgen_26_4.py` | `Worldgen-Suite-26.4.jar` | 1,710 | 18 | 23 | 0 | 4 | 0 | 0 new problems |
| `patch_j25_w3_moboverhaul_26_4.py` | `MobOverhaul-R5-Suite-26.4.jar` | 1,382 | 32 | 6 | 0 | 36 | 0 | 0 new problems |
| `patch_j25_w3_quark_26_4.py` | `Quark-Suite-26.4.jar` | 1,746 | 49 | 30 | 0 | 71 | 0 | 0 new problems |
| **Wave 3 Total** | **4 JARs** | **6,421** | **134** | **89** | **0** | **127** | **0** | **0 regressions** |

---

## Wave 4 — TaCZ, Immersive Vehicles, Combat & Security (22/35 JARs cumulative)

| Slice Script | Target JAR(s) | Classes Scanned | Classes Patched | `Enum.values()` Cached | `Pattern` Hoisted | `ThreadLocalRandom` | `StringBuilder` | `check_jar_links` |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| `patch_j25_w4_tacz_26_4.py` | `TaCZ-Suite-26.4.jar` | 4,563 | 47 | 34 | 2 | 10 | 15 | 0 new problems |
| `patch_j25_w4_iv_26_4.py` | `ImmersiveVehicles-Suite-26.4.jar` | 765 | 14 | 7 | 0 | 23 | 1 | 0 new problems |
| `patch_j25_w4_combat_26_4.py` | `Combat-Weapons-R5-Suite-26.4.jar` | 1,858 | 30 | 29 | 0 | 21 | 0 | 0 new problems |
| `patch_j25_w4_security_26_4.py` | `Security-Suite-26.4.jar` | 829 | 15 | 27 | 0 | 1 | 0 | 0 new problems |
| **Wave 4 Total** | **4 JARs** | **8,015** | **106** | **97** | **2** | **55** | **16** | **0 regressions** |
