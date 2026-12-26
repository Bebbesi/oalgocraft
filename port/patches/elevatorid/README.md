# elevatorid (26.4 -> 26.4 NeoForge, Java 25)

- **Mod ID**: `elevatorid`
- **Version**: `26.4-1.16.8`
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`, bytecode major `69`)
- **Source**: `sources/elevatorid/repo` (`branch 26.4@b8b6789`)
- **Output JAR**: `out/jars/elevatorid-neoforge-26.4-1.16.8.jar`
- **Self-check**: `PASS` — 25 classes, `max_major=69`, 0 errors, 0 warnings, 0 link problems (`verify_jar.py`)

## MC 26.4 Port Changes
- Added missing `loaderVersion = "[13,)"` and `[[accessTransformers]] file = "META-INF/accesstransformer.cfg"` in `META-INF/neoforge.mods.toml`, and aligned `neoforge [26.4.0-beta,)` and `minecraft [26.4,26.5)`.
- Added `META-INF/accesstransformer.cfg` (`public-f net.minecraft.client.gui.components.Checkbox selected`) replacing Architectury Loom's converted access widener.
- Added `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`).
- Updated `elevatorid.mixins.json` `compatibilityLevel` to `JAVA_25`.
- `assets/elevatorid/models/arrow.json`: added missing `"particle": "elevatorid:block/arrow"` texture reference (fixes Gate 4 `MaterialBaker` warning).

## Java 25 Optimizations
- `ElevatorScreen`: made `GUI_TEXTURE` `private static final` (avoid per-instance `Identifier` alloc) and replaced `facingController.getButtons().forEach(...)` lambda in `containerTick()` with a direct enhanced for-loop and cached blockstate reads.
