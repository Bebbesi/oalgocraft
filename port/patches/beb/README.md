# beb (Beautiful Enchanted Books) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream repo:** `https://github.com/CERBON-s-Comissions/Beautiful-Enchanted-Books`
- **Branch / Starting commit:** `26.1.2` @ `d5e7a67a30`
- **License:** `Apache-2.0` (verified in upstream root `LICENSE`, GitHub API SPDX `Apache-2.0`, and `gradle.properties`). Note: Modrinth metadata lists ARR for the pack edition; this PR contains only build scripts and mixin JSON metadata diffs (`changes.patch.txt`, `11,786` bytes, 7 files) with no assets, Java source files, or jars.
- **Mod ID / Version:** `beb` `7.0.0`
- **Dependencies:** `neoforge [26.4,)`, `minecraft [26.4,26.5)`
- **Artifact:** `BEB-neoforge-26.4-7.0.0.jar` (`1,950,613` bytes; `check_jar.py`: 10 classes, max major 69, 2620 entries -> `OK`; `check_json_26_4.py`: `json=878 | ERR=0 WARN=878 INFO=0`)
- **Tested in game:** No (compiled and statically verified with `check_jar.py` and `check_json_26_4.py` only)
- **Removed or reduced features:** None.

## Changes
- `gradle/wrapper/gradle-wrapper.properties`: bumped Gradle wrapper `9.3.0` -> `9.9.4`.
- `settings.gradle`, `build.gradle`, `gradle.properties`, `NeoForge/build.gradle`: switched from Architectury Loom to `net.neoforged.moddev` `2.0.150` targeting MC `26.4` / NeoForge `26.4.0.32-beta` / Java `25`, compiling `../Common/src/main/{java,resources}` directly (excluding `architectury.common.json` and empty `beb.accesswidener`).
- `gradle.properties`: set `minecraft_version=26.4`, `minecraft_version_range=[26.4,26.5)`, `neo_version=26.4.0.32-beta`, `neo_version_range=[26.4,)`.
- `Common/src/main/resources/beb-common.mixins.json`, `NeoForge/src/main/resources/beb.mixins.json`: bumped `compatibilityLevel` `JAVA_17` -> `JAVA_25`.
