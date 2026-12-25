package com.oalgocraft.core.mixin;

import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.npc.villager.AbstractVillager;
import net.minecraft.world.level.Level;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;

/**
 * Lunarians choose their trades in {@code updateTrades()}, but Minecraft calls {@code updateTrades(ServerLevel)}. So
 * they had the trades of a normal villager or wandering trader.
 */
@Pseudo
@Mixin(targets = {
        "earth.terrarium.adastra.common.entities.mob.Lunarian",
        "earth.terrarium.adastra.common.entities.mob.LunarianWanderingTrader"}, remap = false)
public abstract class AdAstraLunarianMixin extends AbstractVillager {
    protected AdAstraLunarianMixin(EntityType<? extends AbstractVillager> type, Level level) {
        super(type, level);
    }

    @Shadow(remap = false)
    protected abstract void updateTrades();

    @Override
    protected void updateTrades(ServerLevel level) {
        this.updateTrades();
    }
}
