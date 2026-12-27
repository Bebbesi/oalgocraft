# oalgocraft_port_compat (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25)

Built-in `PackType.SERVER_DATA` datapack mod registered at `Pack.Position.TOP` (`required = true`, `PackSource.BUILT_IN`, ordered `AFTER` optional `kubejs`) via `AddPackFindersEvent.addPackFinders(...)` that overrides **128** base-suite / KubeJS JSONs activated by our ported MC 26.4 mods — without modifying `C:\oalgo_v3_test\`.

## Overrides (128 JSONs)
1. **56 `data/mekanism_extras/loot_table/blocks/*.json`** — suppressed via `neoforge:mod_loaded: "oalgocraft_disabled"` + `"pools": []` (unregistered `mekanism_extras:*_factory` loot tables activated by `mekmm`).
2. **56 `data/mekanism_extras/recipe/compat/mekmm/factory/*.json`** — suppressed via `neoforge:mod_loaded: "oalgocraft_disabled"`.
3. **2 `data/createfood/recipe/ratatouille/squeezing/{raw_macaroni,raw_sausages}_from_squeezing.json`** — copied from `Create-Suite-26.4.jar` with `"processing_time"` removed.
4. **1 `data/createnuclear/recipe/splashing/nitrate_from_limesand.json`** — copied from `Create-Suite-26.4.jar` with `neoforge:compound` ingredient flattened to `"tfmg:limesand"`.
5. **1 `data/delightful/recipe/integration/create_sa/gilded_quartz_knife.json`** — copied from `FarmersDelight-Suite-26.4.jar` with `"accept_mirrored": true` added.
6. **7 `data/oalgocraft/recipe/bridge/rotary/*.json`** — copied from `C:\oalgo_v3_test\game\kubejs\data\oalgocraft\recipe\bridge\rotary\` with `fluid_input.fluid` renamed to `fluid_input.ingredient` (matching Mekanism 10.8 `mekanism:rotary`).
7. **2 `data/create_dragons_plus/recipe/crafting/{fragile_fluid_tank,levitite_fragile_fluid_tank}.json`** — suppressed via `neoforge:mod_loaded: "oalgocraft_disabled"` (unregistered `create_dragons_plus` items activated in Macro-Wave 2).
8. **1 `data/createdieselgenerators/advancement/recipes/misc/crafting/andesite_girder_strut.json`** — suppressed via `neoforge:mod_loaded: "oalgocraft_disabled"` + `"criteria": {}` (unbound `createdieselgenerators:crafting/andesite_girder_strut` recipe key in `Create-Suite-26.4.jar`).
9. **2 `data/create_dragons_plus/advancement/recipes/{fragile_fluid_tank,levitite_fragile_fluid_tank}.json`** — suppressed via `neoforge:mod_loaded: "oalgocraft_disabled"` + `"criteria": {}` (unbound recipe keys from suppressed `create_dragons_plus` recipes in Macro-Wave 2).
