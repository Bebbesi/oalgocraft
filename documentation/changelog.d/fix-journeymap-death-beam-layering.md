## JourneyMap death beacon beam layering (patcher queued)

- Added `port/tools/patch_journeymap_beacon_depth_26_4.py` and registered it in `port/jar-patches.json` for
  `journeymap-neoforge-26.4-6.0.12.jar`.
- Splits `WaypointBeaconRenderer.submitWaypointBeam` into an opaque inner diamond (`beaconBeam(..., false)`,
  `alpha = 1.0`, `writeDepth = true`, solid phase; also passes Bliss-Vulkan's `gl_Color.a >= 1.0` check) and a
  translucent outer square (`beaconBeam(..., true)`, `alpha = fadeAlpha * 0.4`, `writeDepth = false`) via a new
  `emitBeamPart(..., int partMask)` helper, keeping original `emitBeam` intact.
- Turns `NeoForgeRenderLevelStageEvent.onRenderWorldLastEvent(AfterTranslucentBlocks)` into a no-op (keeping
  `@SubscribeEvent`) to stop double-submitting during `LevelRenderer.executeClassicTransparency`.
- Not yet applied to the live/R2 JAR or tested in-game (tracked in `port-26-journeymap-death-beam-layering`).
