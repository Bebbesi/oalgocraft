- **port-26 (W6 Magic):** added `port/tools/patch_w6_magic_26_4.py` and registered it in `port/jar-patches.json` to fix
  fixed-size `NonNullList.clear()` `UnsupportedOperationException` crashes in `ArsNouveau-Suite-26.4.jar`
  (`TransientCustomContainer.clearContent`), `IronsSpellbooks-Suite-26.4.jar` (`AlchemistCauldronTile.handleUpdateTag`
  and `clearContent`), and `hexerei-26.4.jar` (`BroomEntity.clearContent`, `MixingCauldronTile.clearContent`), guard
  null `Minecraft`/`player`/`level` in `ClientMessageHandler.handleClient` across `ArsNouveau`, `hexerei`, and
  `eidolon_repraised` (fixing the live `ars_nouveau:update_mana` NPE), guard `Level.isLoaded` before `getBlockEntity`
  in `ArsNouveau` `SourcelinkTile.getSurroundingPedestals` and `IPedestalMachine.pedestalList`, and assign discarded
  immutable `Vec3.normalize()` results in `goety-3.2.3.jar` (`FlyingItem.tick`, `MagnetCantrip.callItems`).
  `ForbiddenArcanus-Suite-26.4.jar`, `NaturesAura-Suite-26.4.jar`, and `Mystical-Suite-26.4.jar` audited clean.
