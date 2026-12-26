- **port-26 (W6 Mobs & Bosses):** new `port/tools/patch_w6_mobs_bosses_26_4.py` fixes 8 `NonNullList.clear()`
  `UnsupportedOperationException` crash sites on fixed-size `NonNullList.withSize(...)` inventories
  (`AbyssalAltarBlockEntity`, `NuclearFurnaceBlockEntity`, `TileEntityCapsid`, `AltarOfAbyss_Block_Entity`,
  `AltarOfFire_Block_Entity`) using `Collections.fill(list, ItemStack.EMPTY)`, 26 `MobEffectInstance.getEffect()`
  reference-equality checks (16 `AlexsCaves` `canBeAffected`, 4 `AlexsMobs` `canBeAffected`, and 6 `mowziesmobs`
  `ServerEventHandler` `SUNBLOCK`/`FROZEN` `DeferredHolder` checks) using `Holder.is(Holder)`, and the Sodium
  `VertexConsumerTracker` warning/slow-path on `naturalist` `AnimatedUVVertexConsumer` via a soft-dependency
  `OalgoNaturalistSodiumConsumer` implementing `VertexBufferWriter`.
