# ae2megathings — MC 26.4 Port

- **Mod ID**: `ae2_mega_things`
- **Version**: `26.4-2.0.4`
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Kotlin `2.4.21` (KFF `6.6.0`) / Java 25 (`--release 25`, class major 69)
- **Dependencies**: `AE2-Suite-26.4.jar` (`ae2`, `megacells`, optional `appmek`), `Mekanism-Suite-26.4.jar`, `ae2things-1.4.2-mc26.4.jar`, `kotlinforforge-6.6.0`

## Changes
- Configured Gradle build with Kotlin plugin `2.4.21` targeting `JvmTarget.JVM_25` (matching `kotlinforforge` 6.6.0 / `kotlin-stdlib-2.4.21`).
- `ResourceLocation` -> `Identifier`, `ResourceLocationArgument` -> `IdentifierArgument`.
- `AE2MTItems`, `DISKHousing`, `AbstractDISKDrive`, `ItemDISKDrive`, `FluidDISKDrive`, `ChemicalDISKDrive`: Threaded `Item.Properties` through constructors so NeoForge's `.setId(...)` is preserved (mandatory in MC 26.4).
- `AbstractDISKDrive`: Updated `appendHoverText` to 5-arg signature (`TooltipDisplay` + `Consumer<Component>`), `InteractionResult` (no `InteractionResultHolder`), `player.sendOverlayMessage(...)`, `inventory.selectedItem` / `inventory.selectedSlot`, `placeItemBackInInventory(..., Prediction.SERVER_ONLY)`.
- `ChemicalDISKDrive`: `mekanism.api.chemical.attribute.ChemicalAttributeValidator` -> `mekanism.api.chemical.ChemicalAttributeValidator`, `requestedAddition.stack` -> `requestedAddition.toResource()`.
- `AE2MEGAThingsClient`: Removed obsolete `RegisterColorHandlersEvent.Item` / `FastColor`; kept `StorageCellModels.registerModel`.
- `DISKCellItemArgument` & `MEGAThingsCommand`: Switched to `IdentifierArgument.id()` + `.suggests(...)` (zero custom `COMMAND_ARGUMENT_TYPE` registration needed) and `source.permissions().hasPermission(Permissions.COMMANDS_GAMEMASTER)`.
- `ae2_mega_things.mixins.json`: `compatibilityLevel: "JAVA_25"`, no stale refmap; removed `MixinAE2ThingsCommand` (target `lambda$help$3` no longer exists in `ae2things-1.4.2-mc26.4.jar`; kept verified `MixinDISKCellHandler` and `MixinDISKCellInventory`).
- Data & assets: Fixed all **55** `minecraft:recipe_unlocked` advancement JSONs (`"recipe"` -> `"recipes": [...]`), converted all **55** recipe JSONs to MC 26.4 flat string ingredients, generated all **30** missing `assets/ae2_mega_things/items/*.json` item definitions, updated `META-INF/neoforge.mods.toml` and `pack.mcmeta`.
