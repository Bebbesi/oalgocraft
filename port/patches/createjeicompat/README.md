# createjeicompat — MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 Port

- **Output JAR**: `out/jars/createjeicompat-1.0.3-mc26.4.jar` (31,124 B, 17 classes, max bytecode major `69`)
- **SHA-256**: `A747AF073AD1DCD5032C49378CB8BC390E0DA710974A95AADBFD11C0D7F6F03F`
- **Target Stack**: Minecraft 26.4, NeoForge 26.4.0.32-beta, Create 6.0.11 (`Create-Suite-26.4.jar`), JEI 32.4 (`JEI-Suite-26.4.jar`), Java 25 (`--release 25`), Vulkan.

## Summary of Changes
1. **Removed legacy EMI package** (`emi/` — not present in target stack).
2. **Vulkan / SDL3 Input & Rendering**:
   - Replaced `org.lwjgl.glfw` calls with `com.mojang.blaze3d.platform.InputConstants` (`InputConstants.Type.KEYBOARD`, SDL3 1-based mouse button `1`).
   - Updated `CJCClientSetup` to use NeoForge `ConfigurationScreen` instead of legacy `BaseConfigScreen`.
   - Updated `JeiLayoutRefresher` to use `Minecraft.getInstance().gui.screen()`.
3. **JEI 32.4 & Sequenced Assembly Mixin**:
   - Updated `SequencedAssemblyCategoryMixin` for `Matrix3x2fStack`, `0xFF`-alpha text colors, `add(ingredient)`, `addRichTooltipCallback`, and `SizedFluidIngredient.ingredient().fluids()`.
4. **Metadata & Verification**:
   - Configured `neoforge.mods.toml`, `pack.mcmeta`, and Mixin config (`JAVA_25`, no refmap).
   - Removed template `dev/oalgocraft/port/` stub.
   - Passed `verify_jar.py` (`17 classes, max_major=69, errors=0, warnings=0, check_jar_links.py rc=0: 17 changed classes, 0 new problems`).
