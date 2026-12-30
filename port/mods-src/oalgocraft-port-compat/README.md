# OalgoCraft Port Compat Overrides

Built-in `PackType.SERVER_DATA` datapack mod (`oalgocraft_port_compat`) registered at `Pack.Position.TOP` (`required = true`, `PackSource.BUILT_IN`) for Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Java `25` (`--release 25`, class major `69`).

## Scope
Applies compatibility overrides under `src/main/resources/datapacks/compat_overrides/` without modifying base-suite JARs.

Intentionally excluded to avoid duplicates and clobbering upstream fixes:
- `data/create_dragons_plus/{recipe/crafting,advancement/recipes}/{fragile_fluid_tank,levitite_fragile_fluid_tank}.json` (guarded via `neoforge:registered` by `port/tools/patch_xhbh_recipes_tags_26_4.py`).
- `data/oalgocraft/recipe/bridge/rotary/*.json` (canonical copies live in `kubejs/data/oalgocraft/recipe/bridge/rotary/`).

## Build & Test
```powershell
gradle :jar :test --no-daemon --console=plain
```

## Optional local flatDir repositories
Supply `-PoalgoBaseModsDir=<path>` / `-PoalgoOutJarsDir=<path>` (or env vars `OALGO_BASE_MODS_DIR` / `OALGO_OUT_JARS_DIR`) when compiling against local MC 26.4 suite JARs.
