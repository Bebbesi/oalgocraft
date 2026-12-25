package com.oalgocraft.core.mixin;

import java.util.Map;
import net.minecraft.server.packs.resources.ResourceManager;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.ModifyArg;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Lets Mystical Agriculture find the colours of the essences for its Essence Vessel.
 *
 * <p>{@code listResources} takes a directory and only finds files below it. The mod passes the path of its file, so
 * it loaded no colours and every essence was grey.
 */
@Pseudo
@Mixin(targets = "com.blakebr0.mysticalagriculture.crafting.EssenceVesselColorManager")
public abstract class EssenceVesselColorsMixin {
    @Unique
    private static final String OALGOCRAFT$DIRECTORY = "mysticalagriculture";

    @Unique
    private static final String OALGOCRAFT$FILE = OALGOCRAFT$DIRECTORY + "/essence_vessel_colors.json";

    @Unique
    private static final String OALGOCRAFT$LIST_RESOURCES =
            "Lnet/minecraft/server/packs/resources/ResourceManager;listResources(Ljava/lang/String;"
                    + "Lnet/minecraft/server/packs/resources/ResourceManager$Selector;)Ljava/util/Map;";

    @Shadow(remap = false)
    @Final
    private Map<String, Integer> colors;

    @ModifyArg(
            method = "load",
            at = @At(value = "INVOKE", target = OALGOCRAFT$LIST_RESOURCES),
            index = 0,
            remap = false)
    private String oalgocraft$listDirectory(String path) {
        return OALGOCRAFT$DIRECTORY;
    }

    @ModifyArg(
            method = "load",
            at = @At(value = "INVOKE", target = OALGOCRAFT$LIST_RESOURCES),
            index = 1,
            remap = false)
    private ResourceManager.Selector oalgocraft$onlyColorFile(ResourceManager.Selector selector) {
        return id -> OALGOCRAFT$FILE.equals(id.getPath());
    }

    /**
     * In singleplayer the client gets the map of the server itself, not a copy. The mod clears its map before it
     * copies the new one, which would leave both empty.
     */
    @Inject(method = "setColors", at = @At("HEAD"), cancellable = true, remap = false)
    private void oalgocraft$keepOwnMap(Map<String, Integer> received, CallbackInfo ci) {
        if (received == this.colors) {
            ci.cancel();
        }
    }
}
