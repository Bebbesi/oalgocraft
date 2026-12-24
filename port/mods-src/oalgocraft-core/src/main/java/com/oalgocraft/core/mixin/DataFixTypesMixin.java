package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.mojang.datafixers.DSL;
import com.mojang.datafixers.DataFixer;
import com.mojang.serialization.Dynamic;
import com.oalgocraft.core.resources.StructureTemplateLoading;
import net.minecraft.util.datafix.DataFixTypes;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Offloads cold ({@code fromVersion < toVersion}) {@link DataFixer#update} calls issued from a
 * {@link java.util.concurrent.ForkJoinWorkerThread} onto a dedicated non-ForkJoin daemon thread so
 * DFU's {@code Type.rewrite} {@code CompletableFuture.join()} cannot invoke
 * {@code ForkJoinPool.helpAsyncBlocker()} and re-entrantly steal unrelated chunk-generation tasks
 * on the same stack (causing self-deadlocks on {@code PENDING_REWRITE_CACHE} or cross-thread lock
 * cycles). Once a {@code (DataFixer, DataFixTypes, fromVersion, toVersion)} rule is compiled into
 * DFU's {@code Type.REWRITE_CACHE}, all subsequent calls execute inline until that cache is emptied
 * ({@link com.oalgocraft.core.perf.DataFixerCaches}).
 */
@Mixin(DataFixTypes.class)
public abstract class DataFixTypesMixin {
    @WrapOperation(
            method = "update(Lcom/mojang/datafixers/DataFixer;Lcom/mojang/serialization/Dynamic;II)Lcom/mojang/serialization/Dynamic;",
            at = @At(
                    value = "INVOKE",
                    target = "Lcom/mojang/datafixers/DataFixer;update(Lcom/mojang/datafixers/DSL$TypeReference;Lcom/mojang/serialization/Dynamic;II)Lcom/mojang/serialization/Dynamic;",
                    remap = false
            )
    )
    private <T> Dynamic<T> oalgocraft$offloadColdDfuFromForkJoin(
            DataFixer fixer,
            DSL.TypeReference typeRef,
            Dynamic<T> input,
            int fromVersion,
            int toVersion,
            Operation<Dynamic<T>> original
    ) {
        return StructureTemplateLoading.updateDataFixSafely(
                fixer,
                (DataFixTypes) (Object) this,
                fromVersion,
                toVersion,
                () -> original.call(fixer, typeRef, input, fromVersion, toVersion)
        );
    }
}
