# bughunt-2 Staged Patches

All patches are staged under `out/patches/bughunt/bughunt-2/` (strict zero-collision; `out/jars*`, `out/suites/`, and `out/patches/ratatouille/` were left untouched).

## 1. Ratatouille Creative Tab Fix (`out/jars/ratatouille-1.4.1-mc26.4.jar` / `FarmersDelight-Suite-26.4.jar`)

> **Important — Supersedes `#1804` (`out/patches/ratatouille/`):**
> Do **not** apply `out/patches/ratatouille/org/forsteri/ratatouille/entry/CRCreativeModeTabs.class` from `#1804` without overwriting it with this patch. `#1804` mistakenly assumed `CreateRegistrate.setCreativeTab(BASE_CREATIVE_TAB)` populates `BASE_CREATIVE_TAB` via Registrate's `BuildCreativeModeTabContentsEvent` and emptied `CRCreativeModeTabs`'s `.displayItems(...)` lambda. In reality, `CreateRegistrate.setCreativeTab` only populates `CreateRegistrate.TAB_LOOKUP` (never `AbstractRegistrate.creativeModeTabModifiers`), so `#1804` would have left the `ratatouille:base` Creative Tab completely empty (`0` items) while leaking the hidden `unprocessed_*_matter_fold` items into the Search tab.

- **True root cause:** `AbstractRegistrate.<init>` defaults `defaultCreativeModeTab = CreativeModeTabs.SEARCH`. Because `Ratatouille.REGISTRATE` never called `.defaultCreativeTab((ResourceKey<CreativeModeTab>) null)` (unlike `com.simibubi.create.Create.REGISTRATE`), every Ratatouille item auto-registered a `BuildCreativeModeTabContentsEvent` listener for `minecraft:search`. When Creative Inventory built `CreativeModeTabs.SEARCH`, vanilla first copied `ratatouille:oven` from `ratatouille:base` and then Registrate added `ratatouille:oven` a second time, throwing `IllegalArgumentException: Itemstack 1 ratatouille:oven already exists in the tab's list`.
- **Fix:**
  - `org/forsteri/ratatouille/Ratatouille.class`: Call `.defaultCreativeTab((ResourceKey<CreativeModeTab>) null)` on `CreateRegistrate.create(MOD_ID)` (matching `Create.REGISTRATE`) and call `REGISTRATE.setCreativeTab(CRCreativeModeTabs.BASE_CREATIVE_TAB)` before `CRBlocks.register()` so `CreateRegistrate.TAB_LOOKUP` also tracks all 9 blocks.
  - `org/forsteri/ratatouille/entry/CRCreativeModeTabs.class`: Keep the populated `.displayItems(...)` loop for `ratatouille:base` (preserving exclusion of `UNPROCESSED_RIPEN_MATTER_FOLD` and `UNPROCESSED_MATURE_MATTER_FOLD`) with `IdentityHashMap` deduplication and `null` / `Items.AIR` guards.

## 2. Create: Mechanical Companion `targeted_arrow` Missing Renderer (`out/jars/createmechanicalcompanion-1.9-mc26.4.jar` / `Create-C1-Addons-Suite-26.4.jar`)

- **Root cause:** `ModEntities` registers 5 entity types (`custom_wolf`, `illager_engineer`, `potato_cannon_illager`, `targeted_arrow`, `blueprint_painting`), but `CreateMechanicalCompanion$ClientModEvents` omitted `ModEntities.TARGETED_ARROW` from `ENTITY_RENDERERS`, producing the sole remaining `No renderer registered for ResourceKey[minecraft:entity_renderer / createmechanicalcompanion:targeted_arrow]` warning across all 808 mods (`#1723`, `no_renderer=1 -> 0`). Additionally, `TargetedArrowEntity(Level, LivingEntity, LivingEntity)` called `Arrow(Level, LivingEntity, ItemStack, ItemStack)` which hardcoded `EntityTypes.ARROW` instead of `ModEntities.TARGETED_ARROW.get()`.
- **Fix:**
  - `net/myr/createmechanicalcompanion/CreateMechanicalCompanion$ClientModEvents.class` (paired with `CreateMechanicalCompanion.class`): Register `ENTITY_RENDERERS.registerRenderer(ModEntities.TARGETED_ARROW, TippableArrowRenderer::new);` (native MC 26.4 / Vulkan RenderPearl compatible, `0` GL).
  - `net/myr/createmechanicalcompanion/entity/TargetedArrowEntity.class`: Construct with `super(ModEntities.TARGETED_ARROW.get(), level)` plus exact `AbstractArrow` position/owner/pickupItemStack initialization and null-safe `shooter`/`target` guards so wolf-fired arrows sync, save, and render as `createmechanicalcompanion:targeted_arrow`.

## Verification

- All 5 `.class` files compiled with `javac --release 25` (Temurin `25.0.5.1`).
- `javap -v`: all `major version: 69` (`<= 69`), `0` GL/GLFW/`GlStateManager` references.
- OW2 ASM 9.11 `CheckClassAdapter.verify` + JVM `java -Xverify:all`: `5/5 PASS`.
- `toolchain/verify_jar.py --skip-links` on scratch-spliced copies of both JARs: `0` errors, `0` warnings (`ratatouille`: 125 classes, `createmechanicalcompanion`: 52 classes).
- `patch_manifest.json` validated with `json.load`.
