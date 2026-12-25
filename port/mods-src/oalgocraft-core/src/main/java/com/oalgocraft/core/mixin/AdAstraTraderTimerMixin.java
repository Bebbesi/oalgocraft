package com.oalgocraft.core.mixin;

import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.saveddata.SavedDataType;
import net.minecraft.world.level.saveddata.WanderingTraderData;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * The 26.4 port of Ad Astra does not save when the next wandering Lunarian comes, so every start of the server began the
 * wait of 20 minutes again. Each planet keeps its own time in its own file, apart from that of the normal trader.
 */
@Pseudo
@Mixin(targets = "earth.terrarium.adastra.common.entities.mob.lunarians.LunarianWanderingTraderSpawner", remap = false)
public abstract class AdAstraTraderTimerMixin {
    @Unique
    private static final SavedDataType<WanderingTraderData> oalgocraft$TYPE = new SavedDataType<>(
            Identifier.fromNamespaceAndPath("ad_astra", "lunarian_wandering_trader"),
            WanderingTraderData::new, WanderingTraderData.CODEC);

    @Shadow(remap = false)
    private int spawnDelay;
    @Shadow(remap = false)
    private int spawnChance;

    @Inject(method = "tick(Lnet/minecraft/server/level/ServerLevel;ZZ)I", at = @At("HEAD"))
    private void oalgocraft$load(ServerLevel level, boolean enemies, boolean friendlies,
                                 CallbackInfoReturnable<Integer> result) {
        WanderingTraderData data = level.getDataStorage().computeIfAbsent(oalgocraft$TYPE);
        this.spawnDelay = data.spawnDelay();
        this.spawnChance = data.spawnChance();
    }

    @Inject(method = "tick(Lnet/minecraft/server/level/ServerLevel;ZZ)I", at = @At("RETURN"))
    private void oalgocraft$save(ServerLevel level, boolean enemies, boolean friendlies,
                                 CallbackInfoReturnable<Integer> result) {
        WanderingTraderData data = level.getDataStorage().computeIfAbsent(oalgocraft$TYPE);
        data.setSpawnDelay(this.spawnDelay);
        data.setSpawnChance(this.spawnChance);
    }
}
