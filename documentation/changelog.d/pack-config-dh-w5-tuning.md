- **pack-config / launcher (W5 DH):** layered remaining `config/DistantHorizons.toml` defaults on top of `#955`
  (`ditherDhFade = true`, `lodBiomeBlending = 1`, `enableCloudRendering = false`,
  `maxGenerationRequestDistance = 384`, `realTimeUpdateDistanceRadiusInChunks = 64`, `levelKeyPrefix = "v7"`),
  added `config/seedgen.json` (`enabled`, `shareSeedWithClients`, `serverGeneration` all `false`),
  added an idempotent section-aware `DistantHorizonsConfigMigration` in the C# launcher that repairs low MP streaming
  limits, disables `enableAdaptiveTransferSpeed`, clears `debugWireframe.enableRendering`, and clamps runaway
  `lodChunkRenderDistanceRadius > 512` to `384` while preserving user quality preferences and unlimited `0` caps,
  and updated fresh-install `<= 8`-thread defaults in `ClientSetupService`.
