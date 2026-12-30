## Config optimization, schema fixes, and orphan cleanup

- Removed 116 orphaned config files from removed mods (including `config/aiimprovements-common.toml`).
- Completed committed schemas for `config/nuclearcraftneohaul-local.toml` and `config/Mekanism/world.toml` to eliminate NightConfig correction warnings on startup.
- Added `config/guardvillagers-local.toml` mirror and tuned render, culling, server, tech, and sound configs while preserving all safety invariants (`entityculling`, `ferritecore`, `particle_core`, `voicespells`).
- Cleared the unused password field in `config/resourceful-config-web.json` (`enabled=false`).
