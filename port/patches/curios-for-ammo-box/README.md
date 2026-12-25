# curios-for-ammo-box — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream source:** `nanaios-minecraft-mods/curios_for_ammo_box` (`1.21.1`, license: `GPL-3.0-only`)
- **Artifact:** `curios_for_ammo_box-26.4-1.2.3.jar` (`modId`: `curios_for_ammo_box`, `version`: `1.2.3`)
- **GL/GLFW scan:** `0` (`org/lwjgl/opengl/`, `org/lwjgl/glfw/`, `GlStateManager`)
- **Patch diff:** `changes.patch.txt`

## Summary of 26.4 Changes
- Built against `net.neoforged.moddev` `2.0.150`, NeoForge `26.4.0.32-beta`, Gradle `9.2.1`, Java `25`, `tacz-neoforge-26.4-1.2.0-hotfix2.jar`, and `Curios-Suite-26.4.jar` (`curios` `[18.0.0-alpha,)`).
- Updated `CuriosForAmmoBox.java` from `ModConfig.Type.COMMON` to `ModConfig.Type.LOCAL`.
- Updated `CuriosForAmmoBoxEventHandler.java` from `ResourceLocation` to `Identifier` and `Level#isClientSide()`.
- Migrated `ItemHandlerWithCurios`, `InventoryWithCurios`, `EmptyCuriosItemHandler`, and `MixinCombinedInvWrapper` from `IItemHandler` / `PlayerInvWrapper` / `CombinedInvWrapper` to NeoForge 26.4 `ResourceHandler<ItemResource>` / `PlayerInventoryWrapper` / `VanillaContainerWrapper`.
- Updated TaCZ mixin targets (`MixinAbstractGunItem`, `MixinGunAmmoUnloadHelper`, `MixinGunAnimationStateContext`, `MixinModernKineticGunScriptAPI`) to `ResourceHandler<ItemResource>` and 26.4 lambda signatures (`lambda$canReload$0`, `lambda$hasInventoryAmmo$0`, `lambda$hasAmmoToConsume$1`, `lambda$hasAmmoToConsume$0`), and set `compatibilityLevel` to `JAVA_25` in `curios_for_ammo_box.mixins.json`.
