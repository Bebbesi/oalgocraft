package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.core.perf.IoPoolThreadCap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.ThreadFactory;
import net.minecraft.util.Util;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Replaces vanilla's unbounded {@code Executors.newCachedThreadPool} inside
 * {@link Util#makeIoExecutor(String, boolean)} with a bounded, timed-out
 * {@link java.util.concurrent.ThreadPoolExecutor} via {@link IoPoolThreadCap}.
 *
 * <p>Uses {@code priority = 1100} and {@code require = 0} so mods that {@code @Overwrite}
 * {@code makeIoExecutor} (e.g. Kreno's {@code utilVT} virtual-thread executor) run cleanly without
 * raising {@code InvalidInjectionException}; {@code OalgoMixinPlugin} also skips this mixin when
 * Kreno {@code utilVT} is enabled so virtual threads are never wrapped in a fixed pool.
 */
@Mixin(value = Util.class, priority = 1100)
public abstract class UtilIoPoolCapMixin {
    @WrapOperation(
            method = "makeIoExecutor(Ljava/lang/String;Z)Lnet/minecraft/TracingExecutor;",
            at = @At(
                    value = "INVOKE",
                    target = "Ljava/util/concurrent/Executors;newCachedThreadPool(Ljava/util/concurrent/ThreadFactory;)Ljava/util/concurrent/ExecutorService;",
                    remap = false
            ),
            require = 0
    )
    private static ExecutorService oalgocraft$capIoThreadPool(
            ThreadFactory factory,
            Operation<ExecutorService> original
    ) {
        return IoPoolThreadCap.createIoExecutor(factory, () -> original.call(factory));
    }
}
