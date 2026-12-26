# gundb (TACZ: Durability)

- **Slug:** `gundb`
- **Upstream repository:** https://github.com/Corrinedev/GunDurability-1.21.1
- **Branch / commit:** `main` @ `dd26bb710e81f68782a4477ae0e8f10d6413bed6` (`2.2.3-hotfix`)
- **Licence:** `gradle.properties` declares `MIT`; Modrinth (`tacz-durability`) lists `GPL-3.0-only`. Upstream repository has no `LICENSE` file.
- **Mod id / version:** `gundb` / `2.2.3`
- **Dependencies:** `neoforge` `[26.4,)`, `minecraft` `[26.4,26.5)`, `tacz` `[1.2.0,)`; optional compile-time integration with `jei` and `org.luaj:luaj-jse:3.0.1`.
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.4.1`, Java `25`.
- **Built jar:** `gundb-2.2.3-26.4.jar` (39 classes, max major 69, 128 entries, SHA-256 `fab2120758b7fb8023c67991d4f203d541cddbe42a1d7c5bd10e20a48053421f`).

## Changes

- Upgraded Gradle wrapper to `9.4.1`, ModDevGradle to `2.0.150`, Java toolchain/release to `25`, NeoForge to `26.4.0.32-beta`, and removed Parchment mappings.
- Updated `gradle.properties` ranges to `minecraft_version_range=[26.4,26.5)`, `neo_version_range=[26.4,)`, `loader_version_range=[1,)`, and `gundb.mixins.json` `compatibilityLevel` to `JAVA_25`.
- Replaced CurseMaven 1.21.1 dependencies in `build.gradle` with configurable `-PtaczJar` / `TACZ_JAR` and `-PjeiJar` / `JEI_JAR` (fallback `libs/`) plus `mavenCentral()` for `luaj-jse:3.0.1`.
- Migrated `ResourceLocation` -> `Identifier`, `@EventBusSubscriber` (removed `bus`), `AddReloadListenerEvent` -> `AddServerReloadListenersEvent` (with explicit listener id), `PacketDistributor.sendToServer` -> `ClientPacketDistributor.sendToServer`, and `Player.playNotifySound` -> `Level.playSound`.
- Migrated `CompoundTag` optional getters (`Util.java`, `GunDurability.java`), `Ingredient.getItems()` -> `Ingredient.items()` (`JeiRepairPlugin.java`), `BuiltInRegistries.ITEM.get/getOrThrow` (`ResourceLoader.java`), `FriendlyByteBuf.readLenientJsonWithCodec` with null-safe disabled modifier encoding (`GunModifier.java`), and `SimplePreparableReloadListener<Map<Identifier, JsonElement>>` (`ResourceLoader.java`).
- Updated `ClientGunTooltipMixin` to TaCZ 26.4 `getHeight(Font)` and `extractText(GuiGraphicsExtractor, Font, int, int)` with opaque ARGB text color `0xFF777777`.
- Updated `SetItemDamageFunctionMixin` to `Holder<ContextFloatProvider>` and `Math.clamp` / `Math.floor`.
- Updated `AnvilMenuMixin` to the 5-argument `ItemCombinerMenu` constructor and direct `modifiers.repairItem().test(...)`.
- Updated `AttachmentItemMixin` and `ModernKineticGunMixin` to MC 26.4 `IItemExtension` (`isCombineRepairable`, `enchantment.is(...)`) and added `ItemStackMixin` to preserve 1.21.1 `isDamageableItem`, `isEnchantable`, and `isValidRepairItem` behavior for configured guns and attachments.

## Removed or degraded

- None. All 69 existing JSON files parsed strictly with no errors and required no migration.

## Build and checks

- Gradle build (`gradlew build --no-daemon` via `gradle_gate.py`): `BUILD SUCCESSFUL` (exit 0).
- `check_jar.py`: `OK` (39 classes, max major 69, 128 entries, 0 OpenGL/GLFW/GlStateManager/Fabric API references, all 11 mixin classes present, all JSONs valid).
- Statically verified mixin targets against TaCZ 26.4 and MC 26.4 bytecode: `ClientGunTooltip` (`getHeight` local `height`, `extractText` local `yOffset`), `GunPackLoader.discoverExtensions` -> `scanExtensions`, `AnvilMenu.createResult`, `SetItemDamageFunction.run`, `ItemStack` methods.
- All patch files are UTF-8 without BOM and LF line endings, with no binaries or local paths.

Not tested in game.
