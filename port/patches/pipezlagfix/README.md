# pipezlagfix (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25)
- Source: `sources/pipezlagfix/repo` (`pipezlagfix-1.21.1-1.1.0.jar`)
- Output: `out/jars/pipezlagfix-1.1.0-mc26.4.jar` (9 classes, max_major=69, 0 errors, 0 warnings, 0 link problems)
- Aligned with live `Storage-Addons-Suite-26.4.jar` (`pipez 1.2.33+26.4`).
- Changes:
  - Migrated `TrackingItemHandler` and `MixinItemPipeType` from legacy `IItemHandler` to NeoForge 26.4 Transfer API `ResourceHandler<ItemResource>`.
  - Used `SnapshotJournal<Boolean>` so aborted transactions never falsely record extraction.
  - Added null guards for `tileEntity.getLevel()` and `side`, `volatile` baked config fields, `ModConfig.Type.LOCAL`, and `Permissions.COMMANDS_GAMEMASTER` in `/pipezfix reload`.
  - Updated `pipezlagfix.mixins.json` (`compatibilityLevel: "JAVA_25"`), `MixinPlugin` (reads `pipezlagfix-local.toml` with `pipezlagfix-common.toml` fallback), `pack.mcmeta`, and `neoforge.mods.toml`.
