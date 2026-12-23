package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.client.perf.ModelDedupPools;
import net.minecraft.client.resources.model.geometry.BakedQuad;
import net.minecraft.client.resources.model.geometry.QuadCollection;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.ModifyVariable;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Canonicalizes {@link BakedQuad} (including its 4 {@code Vector3fc} positions, {@code MaterialInfo},
 * {@code BakedNormals}, and {@code BakedColors}) and immutable {@link QuadCollection} instances during
 * model baking. Temporary intern tables are cleared at the end of {@code ModelManager.apply}.
 */
@Mixin(QuadCollection.Builder.class)
public abstract class QuadCollectionBuilderMixin {
    @ModifyVariable(method = "addCulledFace", at = @At("HEAD"), argsOnly = true)
    private BakedQuad oalgocraft$internCulledQuad(BakedQuad quad) {
        return ModelDedupPools.internQuad(quad);
    }

    @ModifyVariable(method = "addUnculledFace", at = @At("HEAD"), argsOnly = true)
    private BakedQuad oalgocraft$internUnculledQuad(BakedQuad quad) {
        return ModelDedupPools.internQuad(quad);
    }

    @Inject(method = "build", at = @At("RETURN"), cancellable = true)
    private void oalgocraft$internQuadCollection(CallbackInfoReturnable<QuadCollection> cir) {
        QuadCollection built = cir.getReturnValue();
        if (built == null || built == QuadCollection.EMPTY) {
            return;
        }
        QuadCollectionAccessor acc = (QuadCollectionAccessor) built;
        QuadCollection canonical = ModelDedupPools.internQuadCollection(
                built,
                acc.oalgocraft$getUnculled(),
                acc.oalgocraft$getNorth(),
                acc.oalgocraft$getSouth(),
                acc.oalgocraft$getEast(),
                acc.oalgocraft$getWest(),
                acc.oalgocraft$getUp(),
                acc.oalgocraft$getDown());
        if (canonical != built) {
            cir.setReturnValue(canonical);
        }
    }
}
