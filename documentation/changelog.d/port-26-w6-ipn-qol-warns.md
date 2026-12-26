- **port-26 (W6 IPN/QoL):** new `port/tools/patch_w6_ipn_qol_warns_26_4.py` demotes the obsolete Forge-9088
  startup `WARN` in `IPNMixinPlugin.resolveMyDependencies()V` (`InventoryProfilesNext-neoforge-26.4-2.3.9.jar`) to
  `INFO` while keeping the defensive dependency check intact, and clears `GameContext.lastWorld` (`dimension = 0`)
  when `CommonClient.Game.level == null` in PingWheel (`VisualsQoL-Shared-Suite-26.4.jar`) so disconnected
  `ClientLevel` instances are not retained on the title screen.
