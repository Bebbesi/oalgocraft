- **port-26 (W6 tech-power):** added `port/tools/patch_w6_tech_power_26_4.py` and registered it in
  `port/jar-patches.json`, fixing 24 confirmed runtime defects across 6 jars (`Powah-26.4.0-alpha.jar`,
  `FluxNetworks-26.4-8.1.0-SNAPSHOT.jar`, `Re-Avaritia-neoforge-26.4-1.4.4-release.jar`, `McJty-Suite-26.4.jar`,
  `Draconic-Suite-26.4.jar`, and `compactmachines-neoforge-7.0.89.jar`); `Mekanism-Suite-26.4.jar` passed clean
  static and log audit with 0 changes. Fixes cover C2S `isLoaded` guards preventing arbitrary chunk force-loading
  (10 handlers), `Identifier.tryParse` fallbacks on malformed saved/spawner NBT (6 sites), `Optional.orElseThrow`/`get`
  crashes in Re-Avaritia and McJty (6 sites), fixed-size `NonNullList.isEmpty()` logic bugs in Re-Avaritia collector/compressor
  tiles, `InfinityClockMenu.quickMoveStack` broken shift-click/stdout spam, and `ClientMachinePacketHandler.setMachineColor`
  client NPE/`AssertionError` guards.
