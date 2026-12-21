# xnet-gases (XNet Gases)

- **Upstream**: https://github.com/Terrails/xnet-gases
- **Branch/Base**: `1.21.1` (commit `95c7ece`, upstream `6.0.2`)
- **License**: `MIT`
- **Status**: `BUILD_GREEN` (**0 errors**, `0/0/0/0/0` GL, `GL11=0`, `VerifyJars` `18 cls / 225 mth / fail=0`, isolated NF `26.4.0.32-beta` server boot `Done (1.895s)!`, 0 mod loading errors)
- **Artifact**: `_build/port-26-jars/xnetgases-26.4-6.0.2-26.4.jar` (`210,623` B, sha256 `018c8696f01022b1dbd54a09525722669a91ce726a6b04caf4c4b90ac29e457d`)
- **Patch**: `changes.patch.txt` (`23,156` B, `547` lines, UTF-8 no BOM, LF, `CR=0`, `NUL=0`, relative `a/`/`b/` paths)

## Summary of MC 26.4 / NF 26.4 Port
- Upgraded ModDevGradle to `2.0.150`, NeoForge to `26.4.0.32-beta`, JDK toolchain to `25`, removed legacy CurseForge/Modrinth publishing plugins, and compiled against local `libs/McJty-Suite-26.4.jar` + `libs/Mekanism-Suite-26.4.jar`.
- Migrated all Mekanism chemical handling from legacy `IChemicalHandler`/`ChemicalStack` to NeoForge 26.4 Transfer API `ResourceHandler<ChemicalResource>` + transactional `Transaction.openRoot()` (`ChemicalMatcher`, `ChemicalChannelSettings`, `ChemicalSensor`).
- Updated `ChemicalMatcher.from(ItemStack)` to use `Capabilities.CHEMICAL.getQueryOnlyCapability(stack)` and `ContainerType.CHEMICAL.getFilledVariant(MekanismBlocks.CREATIVE_CHEMICAL_TANK.getItemHolder(), chemical, tx)`.
- Updated MC/NF 26.4 APIs: `ResourceLocation` -> `Identifier` (`Constants`), `CompoundTag.getInt` -> `getIntOr(..., 0)` (`ChemicalChannelSettings`, `ChemicalLogicChannelSettings`), and `ModConfig.Type.SERVER` -> `ModConfig.Type.SYNCED` (`XNetGases`).
- Updated `neoforge.mods.toml` dependency ranges for `neoforge` `[26.4.0.32-beta,)`, `minecraft` `[26.4,26.5)`, `mekanism` `[10.8,)`, and `xnet` `*`.
