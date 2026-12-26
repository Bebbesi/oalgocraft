# Create Aeronautics: Dyeable Components (`aeronautics_dyeable_components` 1.0.4+mc26.4)

- Output JAR: `aeronautics_dyeable_components-1.0.4+mc26.4.jar` (264926 bytes)
- SHA-256: `2e0db4bc4a5e2da8d0c32d48e5cc6c02070c828e3a872a6a9aab6f94fab37b62`

## Changes
- Ported Gradle build to MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (--release 25)
- Compiled against live aeronautics-neoforge-26.4-1.3.2.jar, offroad-neoforge-26.4-1.3.2.jar, simulated-neoforge-26.4-1.3.2.jar, sable-neoforge-26.4-2.0.7.jar, veil-neoforge-26.4-4.4.1.jar, Create-Suite-26.4.jar, Registrate-MC26.4-1.6.0+nknown.jar
- ResourceLocation -> Identifier across Java sources
- DyeableComponentsBlocks: added .setId(ResourceKey) to all Block/Item properties; mapped DyeColor to standard diffuse RGB int (getTextureDiffuseColor removed in MC 26.4)
- DyeableComponentsCrystalPropagationContexts & DyeableComponentsSpriteShifts: removed unused net.minecraft.Util import
- LevititeCatalystCrystallizationPacketMixin: replaced dyeItem.getDyeColor() with DyeColor.getColor(itemInOffHand); set remap=false and compatibilityLevel=JAVA_25
- DyeableComponentsClientEvents: removed obsolete ItemBlockRenderTypes / ForgeVeilRegisterBlockLayersEvent#registerBlockLayer / duplicate AeronauticsClientEvents.clientLevelTick calls (Aero 26.4 already ticks it)
- Removed obsolete datagen-only classes (pre-generated src/generated/resources copied into src/main/resources)
- Generated all 80 MC 26.4 assets/aeronautics_dyeable_components/items/*.json item definitions
- Normalized pack.mcmeta (min_format=[104,0], max_format=[129,0]) and META-INF/neoforge.mods.toml
