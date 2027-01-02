package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.sugar.Local;
import com.oalgocraft.core.resources.FallbackItemDefinitionPack;
import com.oalgocraft.core.resources.LegacyDataMapBridge;
import com.oalgocraft.core.resources.OalgoWorldgenPackFilter;
import com.oalgocraft.core.resources.TypedResourceManager;
import net.minecraft.server.packs.PackResources;
import net.minecraft.server.packs.PackType;
import net.minecraft.server.packs.resources.MultiPackResourceManager;
import net.neoforged.fml.loading.FMLEnvironment;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.ModifyVariable;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

import java.util.List;

/**
 * Filters legacy 1.21.1 {@code oalgocraft} worldgen/dimension entries out of KubeJS's file resource pack
 * so {@code oalgocraft-core}'s MC 26.4 schemas always win even if {@code kubejs/data/oalgocraft} is unmigrated.
 * Also captures the {@link PackType} via {@link TypedResourceManager} and skips client-only fallback item
 * model synthesis when running on a dedicated server (where {@code LanguageHook} opens a
 * {@link PackType#CLIENT_RESOURCES} manager solely for server-side {@code lang/en_us.json}).
 */
@Mixin(MultiPackResourceManager.class)
public abstract class MultiPackResourceManagerMixin implements TypedResourceManager {
    @Unique
    private PackType oalgo$packType;

    @ModifyVariable(
            method = "<init>(Lnet/minecraft/server/packs/PackType;Ljava/util/List;)V",
            at = @At("HEAD"),
            argsOnly = true
    )
    private static List<PackResources> oalgocraft$filterLegacyKubeJsWorldgen(
            List<PackResources> packs,
            @Local(argsOnly = true) PackType type) {
        List<PackResources> filtered = OalgoWorldgenPackFilter.filterKubeJsPacks(type, packs);
        if (type == PackType.CLIENT_RESOURCES) {
            if (!oalgo$isDedicatedServer()) {
                return FallbackItemDefinitionPack.prependIfNeeded(filtered);
            }
            return filtered;
        }
        if (type == PackType.SERVER_DATA) {
            return LegacyDataMapBridge.prepareServerDataPacks(filtered);
        }
        return filtered;
    }

    @Inject(
            method = "<init>(Lnet/minecraft/server/packs/PackType;Ljava/util/List;)V",
            at = @At("TAIL")
    )
    private void oalgocraft$capturePackType(PackType type, List<PackResources> packs, CallbackInfo ci) {
        this.oalgo$packType = type;
    }

    @Override
    public PackType oalgo$getPackType() {
        return this.oalgo$packType;
    }

    @Unique
    private static boolean oalgo$isDedicatedServer() {
        try {
            return FMLEnvironment.getDist() != null && FMLEnvironment.getDist().isDedicatedServer();
        } catch (Throwable ignored) {
            return false;
        }
    }
}
