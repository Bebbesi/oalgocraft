# gravestonecurioscompat — MC 26.4 / NeoForge 26.4.0.32-beta

- **Modrinth slug:** `gravestone-x-curios-api-compat`
- **Mod ID:** `gravestonecurioscompat`
- **Version:** `4.2.1`
- **License:** `MIT`
- **Upstream repo:** `https://github.com/Leclowndu93150/Corpse-Gravestone-Curios-Compat`
- **Base commit:** `df77c80` (`master`)
- **Outcome:** `PASS` (`.\gradlew.bat :gravestone-curios:26.4:build --no-daemon`, `BUILD SUCCESSFUL`)
- **Built JAR:** `C:\Users\User\Desktop\oalgo\oalgocraft\_build\port-26-4-extra\ported\gravestonecurioscompat-26.4-NeoForge-4.2.1.jar`
- **Verification:**
  - `zipfile.testzip() == None`: PASS
  - `META-INF/neoforge.mods.toml`: `modLoader="javafml"`, `modId="gravestonecurioscompat"`, `version="4.2.1"`, deps `neoforge="[4,)"`, `minecraft="*"`, `gravestone="*"`, `curios="*"`, `baguettelib="*"`
  - Bytecode scan: 9 classes, max class major 69 (Java 25), 0 GL/GLFW/GlStateManager refs
- **Changes:**
  - Added `26.4` NeoForge version for `gravestone-curios` in `settings.gradle.kts` and `build.gradle.kts` (`loaderVersion = "26.4.0.32-beta"`), compiled against live 26.4 `gravestone-neoforge-1.0.42+26.4.jar`, `Curios-Suite-26.4.jar`, and `baguettelib-26.4-NeoForge-2.0.8.jar`.
  - Bumped `gradle-wrapper.properties` to `gradle-9.9.3-bin.zip` and added GTNH Maven in `settings.gradle.kts` for `dev.prism.settings` plugin resolution.
