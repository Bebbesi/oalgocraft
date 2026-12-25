package com.oalgocraft.core.mixin;

import com.oalgocraft.core.trades.LegacyVillagerTrades;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.npc.villager.Villager;
import net.minecraft.world.entity.npc.villager.VillagerData;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** Adds offers for professions of ported mods that have no trade set. */
@Mixin(Villager.class)
public abstract class VillagerLegacyTradesMixin {
    // TAIL so Villager.offers is already initialized; calling getOffers() at HEAD when offers == null recurses into updateTrades.
    @Inject(method = "updateTrades", at = @At("TAIL"))
    private void oalgocraft$addLegacyTrades(ServerLevel level, CallbackInfo ci) {
        Villager villager = (Villager) (Object) this;
        VillagerData data = villager.getVillagerData();
        LegacyVillagerTrades.addOffers(level, villager, data.profession(), data.level(), villager.getOffers());
    }
}
