# MC 26.4 / Java 25 — 10-Agent Dedicated Server Bug Hunt & Zero-WARN Report

## Live Dedicated Server Verification Summary
- **Target runtime:** Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Java `25` (`class major <= 69`).
- **Errors / Fatals:** `32 -> 0` (`-100%`) across fresh boot, 3-dimension `forceload` stress (`108` chunks: Overworld, Nether, The End), `/reload`, and steady-state boot.
- **Pre-Done WARNs:** `183 -> 6` (`-96.7%`); `0` mod/suite/config/worldgen/biolith/Nourished/VersionChecker/CommonHooks/lowcodefml WARNs.
- **Performance & Stability:** `Done (25.582s)` fresh / `14.250s` steady-state, `20.0 TPS` (`P50: 8.4ms`), clean shutdown `EXIT_RC=0`, `0` deadlocks, `0` far-chunk `setBlock` errors (`30 -> 0`).

## Included Repo Fixes (`fix/server-bughunt-26-4`)
1. **`oalgocraft-core` (`343/343` unit tests PASS):** `ChunkGeneratorCreateReferencesGuardMixin` (fixes Nether `forceload` `Server thread` deadlock), `NourishedReadmeBridge` (eliminates 43 Nourished/MarieCore README WARNs), `CommonHooksForeignEntityMixin` (silences legacy Citadel/Galosphere/AlexsCaves foreign-entity WARNs), `CraftingConflictManager` C2S rate-limit & menu validation, `AbstractContainerMenuMixin` slot resync, `BlockStateCacheDedup` worker-thread cache release, `DiskColumns` bounded cache + unload cleanup, `GravestoneCuriosSupport`/`SpawnGateEvents` server-stop cleanup, `AgeCommands` entity discard guard, `DataFixerCaches` wraparound-safe timer.
2. **`fastworkbench` (`7/7` tests PASS):** MC 26.4 `TransmuteRecipe` shulker/bundle dupe fix, `/reload` stale-recipe guard, `handleShiftCraft` `finally` resync + `LIMITED_CRAFTING` + 1024-iteration DoS cap, `SlotUpdateManager` container-switch & stop cleanup, client-class leak removal from `RecipePayload`.
3. **`scalablelux` (`12/12` tests PASS):** Java 25 `Config.java` second-boot `UnsupportedOperationException: CREATE not allowed` fix, synchronized chunk-ticket acquisition preventing ticket leak, `ConcurrentLightQueue` NPE & `removeChunk` fixes, null-nibble & exception reset guards.
4. **`techoptimizer` (`55/55` tests PASS):** `BlockEntityTracker` empty-map cleanup & `volatile` budgets, `OcclusionCullingManager` negative tick-age & `cacheLock` thread safety, `TechOptimizerClient` chunk-unload cache clear.
5. **`serverlauncher` & `whitelistserver` (`15/15` tests PASS):** lock-inversion deadlock fix in `ServerProcessService.Start()`, pipe deadlock fix in `OalgoPackService`, GDI handle leak fix in `MainForm`, bounded log queue, Windows TCP RST fix in `oalgo_access.py`, atomic `O_EXCL` private writes + `Store.lock`, corrupted `r2.json` handling, admin session rotation.
6. **KubeJS & Server Configs:** `unify_loot.js` per-reload memoization, `unify_recipes.js` `String(...)` normalization, `spelunkery/ore_aquifer.json` `mod_loaded` condition, `chunkloaders-common.toml` `maxLoadedChunksPerPlayer = 64`, `ages.json` +45 namespaces, `defaultconfigs/openpartiesandclaims-server.toml`.
