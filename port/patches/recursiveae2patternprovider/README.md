# recursiveae2patternprovider (26.1 -> 26.4 NeoForge, Java 25)

- **Mod ID**: `recursiveae2patternprovider`
- **Version**: `1.1.3`
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`, bytecode major `69`)
- **Source**: `sources/recursiveae2patternprovider/repo` (`branch 26.1@0243770`)
- **Output JAR**: `out/jars/recursiveae2patternprovider-26.4-1.1.3.jar`
- **Dependencies**: `ae2 >= 26.4.0-homebaked` (`AE2-Suite-26.4.jar`), `jei` (optional compileOnly `JEI-Suite-26.4.jar`)
- **Self-check**: `PASS` — 43 classes, `max_major=69`, 0 errors, 0 warnings, 0 link problems (`verify_jar.py`)

## MC 26.4 Port Changes
- `RecursiveAE2PatternProvider`: `ModConfig.Type.COMMON` -> `ModConfig.Type.LOCAL`.
- `WirelessComprehensiveWorkTerminalScreenMixin`: replaced protected `this.recursiveBtn.visible = showRecursive;` with `this.recursiveBtn.setVisible(showRecursive);`.
- `recursiveae2patternprovider.mixins.json`: `compatibilityLevel: "JAVA_25"`, removed stale refmap.
- Updated `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`) and added `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`).
- Verified `RecursivePatternGenerator` uses `WeakReference<RecipeManager>` (no old-world registry/recipe leak).
