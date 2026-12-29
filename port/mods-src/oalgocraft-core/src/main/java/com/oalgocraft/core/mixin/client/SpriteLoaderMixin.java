package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.client.ParallelMipmapRunner;
import com.oalgocraft.core.client.perf.ClientReloadPerfHelper;
import com.oalgocraft.core.perf.OalgoPerfFlags;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.Executor;
import net.minecraft.client.renderer.texture.SpriteContents;
import net.minecraft.client.renderer.texture.SpriteLoader;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import net.minecraft.client.renderer.texture.atlas.SpriteResourceLoader;
import net.minecraft.client.renderer.texture.atlas.SpriteSource;
import net.minecraft.resources.Identifier;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(SpriteLoader.class)
public abstract class SpriteLoaderMixin {
    @Inject(method = "lambda$stitch$2(Ljava/util/Map;I)V", at = @At("HEAD"), cancellable = true)
    private static void oalgocraft$parallelMipmapGeneration(
            Map<Identifier, TextureAtlasSprite> sprites,
            int mipLevel,
            CallbackInfo ci
    ) {
        if (ParallelMipmapRunner.generateMipmaps(sprites, mipLevel)) {
            ci.cancel();
        }
    }

    @Inject(method = "runSpriteSuppliers", at = @At("HEAD"), cancellable = true)
    private static void oalgocraft$batchedRunSpriteSuppliers(
            SpriteResourceLoader resourceLoader,
            List<SpriteSource.Loader> sprites,
            Executor executor,
            CallbackInfoReturnable<CompletableFuture<List<SpriteContents>>> cir
    ) {
        if (!OalgoPerfFlags.FAST_BATCHED_RELOAD || sprites == null || sprites.size() < 256) {
            return;
        }
        cir.setReturnValue(ClientReloadPerfHelper.runBatchedNonNull(
                sprites, supplier -> supplier.get(resourceLoader), executor));
    }
}
