# MekaJadeUpgrades (`mekajadeupgrades-mekanism-addon`)

- **Upstream:** https://github.com/DevDyna/MekaJadeUpgrades (branch `main`)
- **License:** `MIT`
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, JDK 25, Gradle `9.4.1`, ModDevGradle `2.0.150`
- **Dependencies:** `mekanism` (`[10.8,)`) via `Mekanism-Suite-26.4.jar`, `jade` (`*`) via `Jade-mc26.4-NeoForge-26.4.1.jar`
- **Staged jar:** `mekajadeupgrade-1.5-26.4.jar` (`6,791 B`)
- **SHA256:** `956c907e0afe27dea541d63d1abfbc29cd7943388239e1592704185691b7ce6a`
- **Verification:** `0/0/0/0/0 GL11=0` (`3` classes), `VerifyJars: classes=3 methods=15 fail=0`, `testzip=None`, `sigs=0`, isolated NeoForge `26.4.0.32-beta` server boot with `Mekanism-Suite-26.4.jar` + `Jade-mc26.4-NeoForge-26.4.1.jar`: PASS (`0` errors).
- **Patch:** `changes.patch.txt` (UTF-8 no-BOM, LF, relative paths only, 0 leaked local paths)

## Summary of MC 26.4 Changes
- Updated Gradle toolchain to Java 25, ModDevGradle `2.0.150`, NeoForge `26.4.0.32-beta`, compiling against local 26.4 `Mekanism-Suite` and `Jade` jars via env-configurable paths (`OALGO_PORT_JARS` / `OALGO_LIVE_MODS`).
- Removed unused 1.21.1 datagen classes (`src/generated/resources/assets/mekajadeupgrade/lang/en_us.json` already committed).
- Migrated `UpgradeProvider.java` to Mekanism 26.4's data-driven `mekanism.api.upgrade.Upgrade` registry (`MekanismRegistries.Keys.UPGRADES`, `TileComponentUpgrade.getInstalledTypes()`, `IUpgradeHelper.INSTANCE.asStack(holder)`) so all core and addon upgrades are automatically displayed without hardcoded enum switches.
- Migrated Jade UI calls from removed `IElementHelper` to Jade 26.4 `snownee.jade.api.ui.JadeUI` (`JadeUI.item`, `JadeUI.text`) and `ResourceLocation` -> `Identifier`.
