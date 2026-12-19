package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.core.resources.StructureTemplateLoading;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.ResourceManager;
import net.minecraft.world.level.levelgen.structure.templatesystem.StructureTemplate;
import net.minecraft.world.level.levelgen.structure.templatesystem.StructureTemplateManager;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

import java.util.Map;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.Function;

/**
 * Prevents {@link StructureTemplateManager#get(Identifier)} from holding its backing map/segment
 * lock (vanilla {@code ConcurrentHashMap} bin lock or Integrated API's 4-segment Guava
 * {@code LocalCache$Segment} {@code ReentrantLock}) while executing {@code tryLoad} and DFU
 * updates, while preserving the backing {@code structureRepository} instance (including
 * soft-value and expiry policies) and staying composable with {@code HEAD}/{@code RETURN} mixins.
 */
@Mixin(StructureTemplateManager.class)
public abstract class StructureTemplateManagerMixin {
    @Unique
    private final AtomicLong oalgocraft$invalidationEpoch = new AtomicLong();

    @WrapOperation(
            method = "get(Lnet/minecraft/resources/Identifier;)Ljava/util/Optional;",
            at = @At(
                    value = "INVOKE",
                    target = "Ljava/util/Map;computeIfAbsent(Ljava/lang/Object;Ljava/util/function/Function;)Ljava/lang/Object;",
                    remap = false
            )
    )
    private Object oalgocraft$getWithoutHoldingCacheLock(
            Map<Identifier, Optional<StructureTemplate>> repository,
            Object key,
            Function<Identifier, Optional<StructureTemplate>> loader,
            Operation<Object> original
    ) {
        return StructureTemplateLoading.getOrLoadLockFree(
                repository,
                (Identifier) key,
                loader,
                this.oalgocraft$invalidationEpoch
        );
    }

    @Inject(method = "onResourceManagerReload", at = @At("TAIL"))
    private void oalgocraft$bumpEpochOnReload(ResourceManager resourceManager, CallbackInfo ci) {
        this.oalgocraft$invalidationEpoch.incrementAndGet();
    }

    @Inject(method = "remove", at = @At("TAIL"))
    private void oalgocraft$bumpEpochOnRemove(Identifier id, CallbackInfo ci) {
        this.oalgocraft$invalidationEpoch.incrementAndGet();
    }
}
