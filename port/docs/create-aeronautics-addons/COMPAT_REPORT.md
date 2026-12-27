# Create Cross-Mod Compatibility Addons — MC 26.4 / NeoForge 26.4.0.32-beta Audit Report

Audit and port report for all 12 compatibility mods assigned from `d:\Downloads\message.txt` (10 original + `camw` and `unify` added by `@catalog-scout` in #40), updated to the latest upstream release of each project as of **2026-12-27**.

Target environment: **Minecraft 26.4 / NeoForge 26.4.0.32-beta / Java 25 / ModDevGradle 2.0.150 / Create 6.0.11 / Sable 2.0.7 / zero Fabric**.

---

## Summary Matrix

| # | Slug | `d:\Downloads\message.txt` JAR | Latest Upstream Release | Source / Platform | Status | Staged JAR |
|---|---|---|---|---|---|---|
| 1 | `create-otbwg-compat` | `create-otbwg-compat-1.0.jar` | `1.0` (CF `1285600`) | Binary-only (Blizzor, MIT) | **PORTED** (Category A) | `create-otbwg-compat.jar` (514,795 B) |
| 2 | `create-sophback-compat` | `create_sophback_compat-1.0.jar` | `1.0` (MR `BAEkFrvn` / CF `1320115`) | Binary-only (Blizzor, MIT) | **PORTED** (Category A) | `create-sophback-compat.jar` (678,202 B) |
| 3 | `create-oritech-compat` | `createoritechcompat-1.20.1-1.0.jar` | `1.0` (CF `1211589`, file labeled `1.21.1-1.0`) | Binary-only (FixedDolphin927, MIT) | **PORTED** (Category A) | `create-oritech-compat.jar` (10,535 B) |
| 4 | `create-ae2recipes` | `create_ae2recipes-0.2.0+1.21.1.jar` | **`0.2.1+1.21.1`** (CF `1288443`) | Binary-only / `kousuke1902/Create_AE2recipes` (MIT) | **PORTED** (Category A) | `create-ae2recipes.jar` (105,740 B) |
| 5 | `create-o-plenty` | `CreateOPlenty-NeoForge-Create+6.0.7-3.0.jar` | `3.0` (`MehdiNoui/CreateOPlenty`, branch `neoforge-1.21-6.0.7`) | Open-source (MIT) | **PORTED** (Category A) | `create-o-plenty.jar` (27,462 B) |
| 6 | `camw` | `camw-NEOFORGE-1.0.0-1.21.1.jar` | **`1.0.1`** (MR `kx8MW8hf` / CF `1621397`) | Binary-only (Thanatoros, ARR) | **PORTED** (Category A) | `camw.jar` (7,806 B) |
| 7 | `appliedcreate` | `appliedcreate-1.21.1-1.1.7.jar` | **`1.1.8`** (MR `XmZgyZzj` / CF `1474758`; GH `MOAKIEE/AppliedCreate` tag `1.1.7`) | ARR (loliball / MOAKIEE) | **EXCLUDED** (Category B) | — |
| 8 | `create-mekanism-compat` | `create_mekanism_compat-0.1.21.jar` | `0.1.21` (`2b2m-org/CreateAeronauticsMekanismCompat`) | Open-source (MIT) | **EXCLUDED from unified bundle** (Category B) | — |
| 9 | `extremereactors2-createcompat` | `ExtremeReactors2-CreateCompat-1.21.1-1.0.4.jar` | `1.0.4` (`ZeroNoRyouki/ExtremeReactors2-CreateCompat`, CF `934731`) | Open-source | **EXCLUDED** (Category B) | — |
| 10 | `autochefs-delight` | `AutochefsDelight-1.21.1-NeoForge-2.0.3.jar` | **`2.1.1+neoforge`** (`Snownee/AutochefsDelight`, MR `HY0PMpa3`) | Open-source (`ARR`) | **EXCLUDED** (Not Create / Category B) | — |
| 11 | `immersive-mechanical` | `immersive_mechanical-2101.0.0-pre5-fix3.jar` | **`2101.0.0-pre6-fix3`** (`ch1335/immersiveMechanical`, CF `1582996`) | Open-source (custom license) | **EXCLUDED** (Not Create / Category B) | — |
| 12 | `unify` (Uniful) | `unify-1.0a.jar` | `1.0a` (MR `edns7lHB` / CF `1302366`) | Closed-source (`ARR`, LopyLuna) | **EXCLUDED** (Not Create / Category B) | — |

---

## Third-Party Dependency Availability Check (NeoForge MC 26.x, Snapshot 2026-12-27)

Checked via Modrinth API and CFWidget:

| Third-Party Mod | Mod ID | Latest Modrinth / CF Version | NeoForge MC 26.4 Release? |
|---|---|---|---|
| Applied Energistics 2 | `ae2` | Modrinth `26.4.1` (NeoForge) | Yes (not in core unified pack) |
| Mekanism | `mekanism` | Modrinth `26.4.1` (NeoForge) | Yes (not in core unified pack) |
| Biomes O' Plenty | `biomesoplenty` | Modrinth `26.4.1` (NeoForge) | Yes (not in core unified pack) |
| Sophisticated Backpacks | `sophisticatedbackpacks` | Modrinth `26.4.1` (NeoForge) | Yes (not in core unified pack) |
| Oritech | `oritech` | Modrinth/CF `26.1.2` (`2.0.0-exp17`) | 26.1 only (no 26.4 yet) |
| Oh The Biomes We've Gone | `biomeswevegone` | CF `4.4.3` (`1.21.11`) | No |
| ZeroCore2 | `zerocore` | CF `2.4.21` (`1.21.1`) | No |
| Extreme Reactors 2 | `bigreactors` | CF `2.4.28` (`1.21.1`) | No |
| Farmer's Delight | `farmersdelight` | CF `1.3.4` (`1.21.1`) | No |
| Immersive Engineering | `immersiveengineering` | CF `12.4.2-194` (`1.21.1`) | No |
| Kotlin for Forge | `kotlinforforge` | CF `6.7.0` (`1.21.9`) | No |

---

## Category A — Ported to MC 26.4 / NeoForge 26.4.0.32-beta (6 Addons)

All 6 ported mods use `modLoader = "javafml"` (zero `lowcodefml`), `iconFile = "icon.png"` (zero `logoFile`), `type = "optional"` for every third-party mod dependency, UTF-8 JSON without BOM, Java 25 (`max_class_major = 69`), zero OpenGL references, zero mixins, and MC 26.4 schemas. `perf_audit_addon.py` returned **0 errors / 0 warnings / 0 hot-path flags / 0 duplicate textures** on all 6 staged JARs.

| Slug | `modId` | Version | Bytes | SHA-256 | Highlights |
|---|---|---|---|---|---|
| `create-otbwg-compat` | `create_otbwg_compat` | `1.0.0` | `514,795` | `c9a5743ad1898f09153b42f9ea93b0b51e4adc56ef4028b38ae5c7a92fb083c9` | Minimal `@Mod` + `icon.png` + **86 `create:milling` recipes** migrated to string ingredients; 0 collisions with Create; guarded (`biomeswevegone`, `create`). |
| `create-sophback-compat` | `create_sophback_compat` | `1.0.0` | `678,202` | `bd3e0d97073f7c1dffc15bf2b1f1b0c3cf801da64f1b24f979a67a404be0f315` | Minimal `@Mod` + `icon.png` + fixed upstream copy-pasted OTBWG `displayName`/`description` + **57 `create:milling` recipes** migrated; 0 collisions; guarded (`sophisticatedbackpacks`, `create`). |
| `create-oritech-compat` | `createoritechcompat` | `1.0.0` | `10,535` | `a310884d9193a6c9c0b72756db70ce9065da8c427b627f3169bc906ccfb4e8a5` | Clean `@Mod` + generated 64x64 `icon.png` + **18 recipes** (4 crushing, 7 mixing, 3 splashing, 2 smelting, 2 blasting) migrated from 1.20.1 `"item"` -> `"id"`; guarded (`oritech`, `create`). |
| `create-ae2recipes` | `create_ae2recipes` | `0.2.1+26.4` | `105,740` | `d89c5e25caf8241860abfba50e233c29ec59fc11ab81aafb31d6970b5efc5341` | Updated `0.2.0` -> **`0.2.1`**. `DeferredRegister.createItems` registering **16 `incomplete_*` items** + **16 MC 26.4 `items/*.json` definitions** + `icon.png` + **82 recipes** migrated (incl. `fluid_stack` -> `{"amount","ingredient"}`, `flawless_budding_quartz` potion components -> `neoforge:components` inside `SizedFluidIngredient`, float counts -> ints); 81 guarded (`ae2`, `create`), 1 charging guarded (`ae2`, `createaddition`). |
| `create-o-plenty` | `createoplenty` | `3.0.0` | `27,462` | `256d079e704873011254003cc9c653d448d95cc23b0cab3878c4e1ec53d151ee` | From `MehdiNoui/CreateOPlenty` (`neoforge-1.21-6.0.7`). `DeferredRegister.createItems` registering **3 `SandPaperItem`s** + creative tab + 3 MC 26.4 `items/*.json` definitions + 4x upscaled `icon.png` + `data/create/tags/item/sandpaper.json` + **30 recipes** (incl. `neoforge:single` lava -> `{"amount":100,"ingredient":"minecraft:lava"}`) + **3 advancements** (`recipe` -> `recipes`), all guarded (`biomesoplenty`, `create`). Zero runtime BOP Java deps (removed 1.21.1 datagen sources). |
| `camw` | `camw` | `1.0.1` | `7,806` | `41fd36eaf0cc771171929eebd6f7fb8bbc44e0f71954ae61d7ba60098f85630f` | Updated `1.0.0` -> **`1.0.1`**. Minimal `@Mod` + `icon.png` + **3 Sable `physics_block_properties`** (`mekanism_heavy`/`light`/`standard`, verified `sable:mass` & `sable:volume` in Sable `2.0.7`) + **3 block tags with 205 `required: false` `mekanism:*` entries** (zero errors when Mekanism absent; auto-activates when Mekanism `26.4.1` is added). |

*(All Gradle projects live under `D:\Anti\projects\aeronautics-26.4\addons\<slug>\`. All 6 staged JARs live in `D:\Anti\archives\aeronautics-26.4-addons-staging\<slug>.jar`.)*

---

## Category B — Excluded Hard-Java / Non-Create Compat Mods (6 Addons)

None of these 6 mods can safely be bundled into `create-addons-unified-26.4.jar` without missing-dependency errors, missing-mixin-target crashes, or `NoClassDefFoundError`s, and none have standalone features independent of the external mod:

1. **`appliedcreate`** (`v1.1.8` latest, `appliedcreate-1.21.1-1.1.8.jar`; GitHub `MOAKIEE/AppliedCreate` branch `1.21.1-neoforge` lags at tag `1.1.7`, `fdf6fb959e`)
   - **Blockers:** `license="ARR"`, **requires `kotlinforforge` (`[5,)`)** (90/91 classes are Kotlin; no MC 26.4 NeoForge release of Kotlin for Forge exists — max CF is `6.7.0` for `1.21.9`), **hard Java/Mixin dependency on `ae2`** (43/91 classes import `appeng.*` APIs; `ae2` not in unified core pack). All 43 recipes output/require `appliedcreate:*` or `ae2:*`/`extendedae:*` (zero standalone subset).
2. **`create-mekanism-compat`** (`v0.1.21` latest, `2b2m-org/CreateAeronauticsMekanismCompat`)
   - **Blockers:** **100% hard Java/Mixin dependency on Mekanism** — 68/68 classes reference `mekanism.*`, 21/68 reference `dev.ryanhcode.sable`, 0 data files, 0 assets, `modId="mekanism" type="required"`. Cannot load inside the unified bundle when Mekanism is absent. *(Note: Mekanism `26.4.1` NeoForge does exist on Modrinth, so this mod could be ported later as a separate standalone optional JAR for packs that install Mekanism `26.4.1`.)*
3. **`extremereactors2-createcompat`** (`v1.0.4` latest, `ZeroNoRyouki/ExtremeReactors2-CreateCompat`, `modId = "er2create"`)
   - **Blockers:** 43+ classes reference `it.zerono.mods.zerocore` (`zerocore`) and `bigreactors` (`ExtremeReactors2`). Neither `ZeroCore2` nor `ExtremeReactors2` has any MC 26.x release (both max at `1.21.1`). All 14 recipes/advancements reference `er2create:*` or `bigreactors:*`.
4. **`autochefs-delight`** (`v2.1.1+neoforge` latest, `Snownee/AutochefsDelight`)
   - **Blockers:** **Not a Create addon** (0 refs to `simibubi/create`, 0 data, 0 assets). 8/14 classes and `autochefsdelight.mixins.json` directly target `farmersdelight` (`CookingPotBlockEntity`, etc.). Farmer's Delight NeoForge has no MC 26.x release (max `1.21.1`). Upstream `26.1-fabric` branch is Fabric-only (excluded per zero-Fabric policy).
5. **`immersive-mechanical`** (`v2101.0.0-pre6-fix3` latest, `ch1335/immersiveMechanical`)
   - **Blockers:** **Not a Create addon** (0 refs to `simibubi/create`); it is an Immersive Engineering multiblock machinery addon. 160/264 classes directly reference `blusunrize.immersiveengineering` plus mixins and access transformer. Immersive Engineering has no MC 26.x release (max `1.21.1`).
6. **`unify` (Uniful)** (`v1.0a` latest, `unify-1.0a.jar`, LopyLuna)
   - **Blockers:** **Closed-source (`ARR`)** (`LopyLuna/Create-Unify` is the older 1.20.1 Create-Unify repo), **0 references to `simibubi/create`**, **0 references to `dev/ryanhcode/sable`**, and uses **9 invasive global mixins** (`BlockMixin`, `BlockStateBaseMixin`, `BuildCreativeModeTabContentsEventMixin`, `CreativeModeTabMixin`, `ItemMixin`, `ItemStackMixin`, `LevelChunkSectionMixin`, `LevelMixin`, `RecipeManagerMixin`) to rewrite ores/ingots/tags across unrelated third-party mods not present in this pack.
