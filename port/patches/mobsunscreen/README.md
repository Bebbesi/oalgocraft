# mobsunscreen — MC 26.4 / NeoForge 26.4.0.32-beta

- **Modrinth slug:** `mob-sunscreen`
- **Mod ID:** `mobsunscreen`
- **Version:** `2.3.0`
- **License:** `MIT`
- **Upstream repo:** `https://gitlab.com/kreezxil/mob-sunscreen`
- **Base branch:** `neoforge/26.3`
- **Outcome:** `PASS` (`.\gradlew.bat build --no-daemon`, `BUILD SUCCESSFUL`)
- **Built JAR:** `C:\Users\User\Desktop\oalgo\oalgocraft\_build\port-26-4-extra\ported\mobsunscreen-neoforge-26.4-2.3.0.jar`
- **Verification:**
  - `zipfile.testzip() == None`: PASS
  - `META-INF/neoforge.mods.toml`: `modLoader="javafml"`, `modId="mobsunscreen"`, `version="2.3.0"`, deps `minecraft="[26.4,26.5)"`, `neoforge="[26.4.0.32-beta,)"`
  - Bytecode scan: 10 classes, max class major 69 (Java 25), 0 GL/GLFW/GlStateManager refs
- **Changes:**
  - Bumped `net.neoforged.moddev` from `2.0.148` to `2.0.150` in `build.gradle`.
  - Updated `gradle.properties` for `minecraft_version=26.4`, `minecraft_version_range=[26.4,26.5)`, `neoforge_version=26.4.0.32-beta`, `neoforge_version_range=[26.4.0.32-beta,)`.
