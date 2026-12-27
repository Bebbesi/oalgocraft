# Steel armor blocks (`s_a_b`) — MC 26.4 Port

- **Source**: `sources\sab\jars\s_a_b-1.4.3-neoforge-1.21.1.jar` + `sources\sab\decompiled\` (MCreator mod, 394 `.java` files / 531 `.class` files)
- **Output JAR**: `out\jars\s_a_b-1.4.3-mc26.4.jar`
- **Size**: `1,714,689` bytes
- **SHA-256**: `F94C24C28D3DD410F1FF211A853B54FDAFF0E70FFB20821CCBAB5F7A44E5AC6E`
- **Classes**: `531` (`max_major=69`, compiled with `--release 25`)
- **Mod ID / Version**: `s_a_b` / `1.4.3-mc26.4`
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Java `25` / Vulkan

## Verification

```
[PASS] s_a_b-1.4.3-mc26.4.jar: 531 classes, max_major=69, errors=0, warnings=0
[LINK] check_jar_links.py rc=0:
  531 changed classes, 0 new problems
SUMMARY: jars=1 errors=0 warnings=0
```

- `META-INF/MANIFEST.MF`: `133` bytes (<= 64 KiB)
- `pack.mcmeta`: `min_format: [104, 0]`, `max_format: [129, 0]`
- `META-INF/neoforge.mods.toml`: `loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`
- `assets/s_a_b/items/*.json`: `388` generated (`387` blocks + `rustedsteel`)
- `data/s_a_b/recipe/*.json`: `66` flattened string-ingredient recipes (`glassarmor.json` dropped — output was `s_a_b:deleted_mod_element`)
- `data/s_a_b/loot_table/blocks/*.json`: `387` intact
- `data/s_a_b/block_armor/` and `data/valkyrienskies/vs_mass/s_a_b.json`: preserved for compat
- Zero OpenGL/GLFW/`GlStateManager`/RenderSystem refs, zero mixins, zero ATs, zero `ClientLevel` leaks, zero `new ItemStack` in `<clinit>`, zero invalid JSON, zero plural duplicate tag/recipe dirs.

## Caveats

- Dropped legacy MC 1.20.1 plural `data/s_a_b/recipes/` (ignored by MC 1.21.1+; contained stale stair/slab typos such as `s_a_b:lghtsteelstairscoloredparade` and `tfmg:*` refs), plural `data/minecraft/tags/{blocks,items}/`, plural `data/s_a_b/tags/blocks/`, and stale 1.20.1 `data/s_a_b/tags/items/`.
- Dropped `data/s_a_b/recipe/glassarmor.json` because its output was the deleted MCreator placeholder `s_a_b:deleted_mod_element`.
- `FallingBlock.getDustColor(...)` added to `RustedsteelblockBlock` (`0x8B4513`) and `SandbagBlock` (`0xD2B48C`); obsolete `MapCodec` / `simpleCodec` removed (removed from MC 26.4 `BlockBehaviour`).
- `CardboardBlock` retains `getFlammability`/`getFireSpreadSpeed` methods verbatim (compiled cleanly without errors; note NeoForge 26.4 `IBlockExtension` no longer declares them as overrides).
- `data/s_a_b/block_armor/` and `data/valkyrienskies/vs_mass/s_a_b.json` are kept intact as passive data files for optional compat mods.
