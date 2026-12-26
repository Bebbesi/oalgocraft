# Lovely Lib: MC 26.4 port

- **Slug:** `lovelylib`
- **Upstream repository:** `https://github.com/heria-zone/lovelylib`
- **Branch / commit:** `release (project folder `src/lovelylib-1.21.1`)` @ `b46092277cd833925a5eb02c877938dea8a1fa61`
- **Licence (LICENSE file at that commit):** conflicting: LGPL-3.0 and All Rights Reserved (`LICENSE` at this commit is the "GNU LESSER GENERAL PUBLIC LICENSE, Version 3, 29 June 2007"; `gradle.properties` at the same commit says `lib_license=All Rights Reserved`, which ends up in the mod metadata; Modrinth says LGPL-3.0-only)
- **Mod id / version:** `lovelylib` / `1.0.0`
- **Dependencies:** hzlib `[1.0.0,)` (the 26.4 port), geckolib `[5.6-alpha-1,)`
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Java 25
- **Built jar:** `lovelylib-neoforge-26.4-1.0.0.jar`

## Changes

- Minecraft 26.4, NeoForge `26.4.0.32-beta`, GeckoLib `5.6-alpha-1` from its Maven repository. The Fabric and Forge modules are not included in the build. `interfaceinjections.json` shows the compiler the interfaces that GeckoLib adds by mixin. The build needs `-Phzlib_project_path=<path to the ported hzlib project>`.
- **For dependent mods:** as upstream, this library registers no items and only ships the item models in `models/item`. The mod that registers the spawn items must provide `items/<name>.json`, with `range_dispatch` on `hzlib:item_predicate` where it used model `overrides`, and must set the item id.
- Models and animations moved to `assets/lovelylib/geckolib/`, contents unchanged.
- **API change:** `ColorArgumentType` uses the new `SerializableArgument` system and `ColorArgumentTypeInfo` is replaced by the constant `ColorArgumentType.TYPE`. As upstream, the library does not register it: a mod whose commands use it must register it in `command_argument_type`.
- **API change, recipes:** results are `ItemStackTemplate`, ingredient lists are `List<Ingredient>`, subclasses implement `recipeSerializer()`.
- **API change:** tooltip helpers take `Consumer<Component>` instead of `List<Component>`; item use returns `InteractionResult`. `LovelySpawnItem` extends the vanilla `SpawnEggItem`.
- `RobotLookControl` extends `StandardLookControl`; dye items come from `Items.DYE`; team colours use `TeamColor`; commands use the new permission check.
- NBT access, damage, teleport and entity saving follow the 26.4 API.

## Removed or degraded

- The robot registry file has a new id (`lovelylib:lovely_robot_registry`), so a registry file from an older version is not read. Entries are registered again when the robots load.

## Build and checks

- `build`: successful (the project has no tests).
- `check_jar.py`: OK. The mixin configurations are empty and there is no access transformer.
- Not tested in game.

## Use

Private LAN server use, patch only: do not redistribute the modified jar or its assets.
