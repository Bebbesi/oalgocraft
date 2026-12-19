package com.oalgocraft.playtest.mixin.profiler;

import com.oalgocraft.playtest.StartupProfiler;
import java.util.Optional;
import net.minecraft.core.Registry;
import net.minecraft.server.packs.resources.ResourceManager;
import net.minecraft.tags.TagLoader;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(TagLoader.class)
public abstract class TagLoaderMixin {
    @Unique
    private static final ThreadLocal<Long> oalgo$tagStart = new ThreadLocal<>();

    @Inject(method = "loadPendingTags", at = @At("HEAD"))
    private static <T> void oalgo$onLoadPendingHead(
            ResourceManager resourceManager,
            Registry<T> registry,
            CallbackInfoReturnable<Optional<Registry.PendingTags<T>>> cir
    ) {
        oalgo$tagStart.set(System.nanoTime());
    }

    @Inject(method = "loadPendingTags", at = @At("RETURN"))
    private static <T> void oalgo$onLoadPendingReturn(
            ResourceManager resourceManager,
            Registry<T> registry,
            CallbackInfoReturnable<Optional<Registry.PendingTags<T>>> cir
    ) {
        Long start = oalgo$tagStart.get();
        oalgo$tagStart.remove();
        if (start != null && registry != null) {
            StartupProfiler.recordSlow("tag_load", registry.key().identifier().toString(), System.nanoTime() - start);
        }
    }
}
