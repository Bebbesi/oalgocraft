# Specifica Overlay Config/KubeJS — Allineamento Upstream `v1.0.37` (`521396f6`)

Questa specifica descrive l'allineamento pulito delle configurazioni e degli script KubeJS R4/R5 sopra la base upstream `v1.0.37` (`521396f6`), senza modificare i file core upstream.

## File Overlay Base (`v1.0.37`)
- `config/DistantHorizons.toml`
- `config/oalgocraft/ages.json` (16-Age overhaul `#1144` + Aeronautics/Sable/Offroad/Simulated + `#1142` anvils)
- `config/almostunified/*`
- `config/create_dragons_plus-common.toml` (`#1143`)
- `config/immersive_optimization.json` (`#1143`)
- `kubejs/assets/distanthorizons/shaders/ssao/blaze/frag.fsh` (`#1145` DH SSAO Veil fix; complementare a `Sable v9` `sable-dh-veil-26-4`)
- `kubejs/assets/legendarytooltips/frame_definitions.json` (`#1144`)
- `kubejs/client_scripts/jei_cleanup.js` (`#1141`)
- `kubejs/server_scripts/unify_recipes.js`
- `kubejs/server_scripts/unify_loot.js`

## Aggiunte R4/R5 Applicati sull'Overlay
1. **`ages.json`**: aggiunti esclusivamente i namespace R4/R5 mancanti ai rispettivi tier di Age (`0` duplicati, `0` riferimenti residui a `immersivegeology`).
2. **`frame_definitions.json`**: aggiunti i selettori `@namespace` mancanti per R4/R5 coerenti con i tier di `v1.0.37` (`0` duplicati, `0` riferimenti residui a `immersivegeology`).
3. **Unificazione (`unify_recipes.js` & `unify_loot.js`)**:
   - `galosphere:{raw_silver,silver_ingot,silver_nugget,silver_block,raw_silver_block}` -> `iceandfire:*`
   - `{extradelight,hearthandharvest}:salt` -> `expandeddelight:salt`
   - Pattern MC 26.4 senza chiamate precoci a `Item.of`.

## Note Mod Base C1 Pre-esistenti
- `simulated` (`1.3.2`): shader asset mancante `simulated:native/end_sea_shadow.vsh` in `EndSeaShadowPass.<init>:40` durante il rendering client di `minecraft:the_end`.
- `ratatouille`: loop ridondante `Ratatouille.REGISTRATE.getAll(Registries.ITEM)` in `CRCreativeModeTabs.BASE_CREATIVE_TAB` che duplica `ratatouille:oven` su `BuildCreativeModeTabContentsEvent` (fix pronto in `CRCreativeModeTabs.class`).
