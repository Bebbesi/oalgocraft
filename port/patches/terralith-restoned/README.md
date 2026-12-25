# terralith-restoned — MC 26.4 / NeoForge 26.4.0.32-beta

- **Modrinth slug:** `terralith-restoned`
- **Mod ID:** `terralith_restoned`
- **Version:** `1.3.1`
- **License:** `MIT`
- **Upstream repo:** `https://github.com/catter1/Terralith_ReStoned`
- **Base commit:** `951e52c` (`main`)
- **Outcome:** `PASS` (packaged directly with zero source changes)
- **Built JAR:** `C:\Users\User\Desktop\oalgo\oalgocraft\_build\port-26-4-extra\ported\terralith-restoned-neoforge-26.4-1.3.1.jar` (7,070 bytes)
- **Verification:**
  - `zipfile.testzip() == None`: PASS
  - `META-INF/neoforge.mods.toml`: `modLoader="lowcodefml"`, `modId="terralith_restoned"`, `version="1.3.1"`, deps `minecraft="[1.20,)"`, `terralith="[2.0,)"`
  - Bytecode scan: 0 classes (`lowcodefml` datapack mod), 0 GL/GLFW/GlStateManager refs
- **Notes:**
  - Pure datapack mod (`data/minecraft/worldgen/placed_feature/*.json`); `pack.mcmeta` already has `min_format=15`, `max_format=999` and `neoforge.mods.toml` already allows `minecraft="[1.20,)"`.
  - Excluded `fabric.mod.json` and `quilt.mod.json` when packaging the NeoForge JAR.
