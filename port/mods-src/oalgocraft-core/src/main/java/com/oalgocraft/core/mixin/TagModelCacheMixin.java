package com.oalgocraft.core.mixin;

import com.oalgocraft.core.cache.model.TagModelCache;
import java.util.List;
import java.util.Map;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.ResourceManager;
import net.minecraft.tags.TagLoader;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Serves {@link TagLoader#load(ResourceManager)} from the persistent fingerprint-validated
 * binary disk cache ({@link TagModelCache}) on warm boots and world reloads.
 */
@Mixin(TagLoader.class)
public abstract class TagModelCacheMixin {
    @Shadow
    @Final
    private String directory;

    @Unique
    private static final ThreadLocal<Boolean> OALGO$SHOULD_STORE = ThreadLocal.withInitial(() -> Boolean.FALSE);

    @Inject(method = "load", at = @At("HEAD"), cancellable = true)
    private void oalgo$tryLoadTagCache(
            ResourceManager resourceManager,
            CallbackInfoReturnable<Map<Identifier, List<TagLoader.EntryWithSource>>> cir
    ) {
        if (!TagModelCache.isCacheable(this.directory, resourceManager)) {
            OALGO$SHOULD_STORE.set(Boolean.FALSE);
            return;
        }
        Map<Identifier, List<TagLoader.EntryWithSource>> cached =
                TagModelCache.tryLoad(this.directory, resourceManager);
        if (cached != null) {
            OALGO$SHOULD_STORE.set(Boolean.FALSE);
            cir.setReturnValue(cached);
        } else {
            OALGO$SHOULD_STORE.set(Boolean.TRUE);
        }
    }

    @Inject(method = "load", at = @At("RETURN"))
    private void oalgo$storeTagCache(
            ResourceManager resourceManager,
            CallbackInfoReturnable<Map<Identifier, List<TagLoader.EntryWithSource>>> cir
    ) {
        if (Boolean.TRUE.equals(OALGO$SHOULD_STORE.get())) {
            OALGO$SHOULD_STORE.set(Boolean.FALSE);
            TagModelCache.store(this.directory, resourceManager, cir.getReturnValue());
        }
    }
}
