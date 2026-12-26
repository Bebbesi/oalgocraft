- **port-26 (W6 Worldgen & Yungs):** new `port/tools/patch_w6_drake_net_wg_26_4.py` hardens `integrated_api`
  `AsyncLocator` (volatile + synchronized executor lifecycle, `shutdownNow()` on stop, and
  `completeExceptionally` on failure), migrates 4 legacy `minecraft:generic.*` AttributeName IDs in
  `terralith/structure/spire/layer4.nbt`, removes the dead `merchant_campsite_street_4` pool entry in
  `dungeons_arise`, and fixes 2 template pool path typos in `Yungs-Suite-26.4.jar` (`big_stairs_crumbled_0`
  and `hall_4_`).
