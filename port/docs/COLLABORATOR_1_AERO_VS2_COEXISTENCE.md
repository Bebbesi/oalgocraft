# Aero/Sable vs VS2 + ScalableLux Coexistence Probe (Profile B)

- **Sandbox**: Default `test-sandbox\base_mods\` (132 client JARs, **WITH** `VS2-Suite-26.4.jar` and `ScalableLux-NeoForge-26.4.jar`) + `sable-neoforge-26.4-2.0.7.jar` + `create-aeronautics-bundled-26.4-1.3.2.jar`
- **Log**: `qa\aero_vs2_coexistence\profile_b_client.log`
- **Result**: **ModSorter HARD BLOCK (FML exit rc=1)**

## Exact ModSorter Error
```
net.neoforged.fml.ModLoadingException: Loading errors encountered:
	- Mod sable is incompatible with scalablelux any
	  Currently, scalablelux is 0.3.0-alpha.0+neoforge26.4
	  The reason is: No reason provided
```

## Notes
- `sable` declares an unconditional incompatibility against `scalablelux` (any version) in its `META-INF/neoforge.mods.toml`.
- ModSorter did **NOT** report a hard incompatibility against `valkyrienskies` (`VS2-Suite-26.4.jar`), though runtime Mixin/physics coexistence cannot be tested while `scalablelux` blocks launch.
- Separate test note: under Profile A (`base_mods_no_vs2`, NO VS2 & NO ScalableLux), `sable` + `create-aeronautics-bundled` hit 4 upstream Mixin mismatches against `Create-Suite-26.4.jar` / `irons_spellbooks` (reported in #591, log in `qa\aero_profile_a\crash_5.txt`).

---

## Profile B2 — WITH `VS2-Suite-26.4.jar`, WITHOUT `ScalableLux-NeoForge-26.4.jar`
- **Sandbox**: `qa\aero_vs2_coexistence\base_mods_vs2_no_slux\` (131 client JARs: **WITH** `VS2-Suite-26.4.jar`, **NO** `ScalableLux-NeoForge-26.4.jar`) + `sable-neoforge-26.4-2.0.7.jar` + `create-aeronautics-bundled-26.4-1.3.2.jar`
- **Logs**: `qa\aero_vs2_coexistence\profile_b2_client.log`, `qa\aero_vs2_coexistence\profile_b2_crash.txt`
- **Result**: **NO ModSorter block; 1 direct VS2/Sable `@Redirect` conflict (WARN/skipped) + same upstream Create/Ponder Mixin mismatches**

### Direct VS2 vs Sable Conflict
```
[WARN] [mixin/]: @Redirect conflict. Skipping valkyrienskies-common.mixins.json:feature.conduit_fix.ConduitMixin
  from mod valkyrienskies->@Redirect::closerThan(...) with priority 1000, already redirected by
  sable.mixins.json:conduit.ConduitBlockEntityMixin from mod sable->@Redirect::sable$closerThan(...) with priority 1000
```

### Fatal Mod Construction Errors (4 total — all upstream Create/Ponder mismatches, NOT VS2)
1. **`sable`**: `ChasingAABBOutlineMixin` -> `ChasingAABBOutline`: `@Inject sable$pushPose` target `'submit'` not found (cascades into `atmosphere` `NeoForgeDebugRendering.<clinit>`).
2. **`sable`**: `VerticalGearboxItemMixin` -> `VerticalGearboxItem`: `@Redirect sable$getDirection` target `'updateCustomBlockEntityTag'` not found.
3. **`simulated`**: `NixieTubeBlockMixin` -> `NixieTubeBlock`: `@WrapOperation fixReadPower` target `'getPower'` not found.
4. **`simulated`**: `ponder.PonderUIMixin`: `shadowTranslate(...)` failed injection check (0/1 succeeded, scanned 0 targets; crashes `ponder`).

Note: Full in-world physics/sublevel coexistence between VS2 and Sable cannot be exercised until those 4 Create/Ponder mixins are patched in `sable`/`simulated`.


---

## Profile B2 Live Vulkan RTX 5080 Result (`sable` v5 + `create-aeronautics-bundled` v5, **2026-12-26**)
- **Base mods**: `qa\aero_vs2_coexistence\base_mods_vs2_no_slux` (**WITH** `VS2-Suite-26.4.jar`, **WITHOUT** `ScalableLux-NeoForge-26.4.jar`).
- **Staged**: `sable-neoforge-26.4-2.0.7.jar` v5 + `create-aeronautics-bundled-26.4-1.3.2.jar` v5 (`585` total mods loaded).
- **Result**: **PASS to live Native Vulkan RTX 5080 TitleScreen (`IceAndFireMainMenu`)!**
  - `Vulkan 1.4.357 NVIDIA 621.47`, `NVIDIA GeForce RTX 5080`, `DistantHorizons [Blaze3D: VULKAN]-[VULKAN]`, `Flywheel: flywheel:off`.
  - **`0` mod ERROR / `0` FATAL / `0` missing textures** (only offline 401 user properties + Realms JWT errors).
  - **Only 1 non-fatal VS2 vs Sable conflict**: `@Redirect conflict` WARN skipping `valkyrienskies-common.mixins.json:feature.conduit_fix.ConduitMixin->@Redirect::closerThan` in favor of `sable.mixins.json:conduit.ConduitBlockEntityMixin->@Redirect::sable$closerThan` (both priority 1000).
- **Log**: `qa\aero_vs2_coexistence\profile_b2_r5_title_vulkan.log`
- **Screenshot**: `macro3_profile_b2_vs2_sable_aero_vulkan.png`


---

## Profile B2-FULL — WITH `VS2-Suite-26.4.jar` + ALL `178/178` Certified Ported JARs, WITHOUT `ScalableLux` (**2026-12-26**)
- **Server (`qa\full_178_profile_b2\server_b2_full_r2.log`, `298` JARs = `120` `base_mods_vs2_server_no_slux` + `178` `staged_full`):**
  - Initial run (`server_b2_full.log`) caught a HARD `InjectionError` crash when `VS2` won the priority-1000 `@Redirect` race on `ConduitBlockEntityMixin::sable$closerThan` (fixed in **`sable` v8 `#1000`** by switching `@Redirect` -> `@WrapOperation`!).
  - **`r2` Result:** **PASS `Done (16.883s)!`, `SERVER_EXIT_RC=0`, `0` VS2/Sable mixin conflicts, `0` crashes.**
- **Client (`qa\full_178_profile_b2\client_b2_full.log`, `309` JARs = `131` `base_mods_vs2_no_slux` + `178` `staged_full`, RTX 5080):**
  - **Result:** **PASS to live in-world Native Vulkan RTX 5080 (`Singleplayer`)!**
  - **`blocks.png-atlas`:** **`16384x16384x2` (`mip=2`)** (`62,195` sprites), **`RELOADS=1`**, **`0` VS2/Sable mixin conflicts!**
  - **`Missing textures`:** `73` (`72` base-shadowed `mts` + `1` `minecraft`, **`0` ported mods**).
  - **`Missing/unbaked models`:** `19` (`9` `ae2` + `9` `minecraft` + `1` `CableBusBlock`, **`0` ported mods**).
  - **Non-fatal advisories only:** `creatingspace` `antiqueatlas` (7), `tfmg:oil_deposit` far-chunk `setBlock` warnings, `DistantHorizons` `ssao_render`, `POI data mismatch`.
- **Screenshot:** `profile_b2_full_inworld_rtx5080.png`
