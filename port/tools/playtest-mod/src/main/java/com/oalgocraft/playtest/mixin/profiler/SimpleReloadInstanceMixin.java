package com.oalgocraft.playtest.mixin.profiler;

import com.oalgocraft.playtest.StartupProfiler;
import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.Executor;
import net.minecraft.server.packs.resources.PreparableReloadListener;
import net.minecraft.server.packs.resources.ReloadInstance;
import net.minecraft.server.packs.resources.ResourceManager;
import net.minecraft.server.packs.resources.SimpleReloadInstance;
import net.minecraft.util.Unit;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.ModifyVariable;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(SimpleReloadInstance.class)
public abstract class SimpleReloadInstanceMixin {
    @Unique
    private static final ThreadLocal<long[]> oalgo$reloadCtx = new ThreadLocal<>();

    @ModifyVariable(method = "create", at = @At("HEAD"), argsOnly = true, ordinal = 0)
    private static boolean oalgo$forceProfiled(boolean profiled) {
        return true;
    }

    @Inject(method = "create", at = @At("HEAD"))
    private static void oalgo$onCreateHead(
            ResourceManager resourceManager,
            List<PreparableReloadListener> listeners,
            Executor backgroundExecutor,
            Executor gameExecutor,
            CompletableFuture<Unit> alsoWaitedFor,
            boolean profiled,
            CallbackInfoReturnable<ReloadInstance> cir
    ) {
        int id = StartupProfiler.nextReloadId(listeners != null ? listeners.size() : 0);
        oalgo$reloadCtx.set(new long[]{id, System.nanoTime()});
    }

    @Inject(method = "create", at = @At("RETURN"))
    private static void oalgo$onCreateReturn(
            ResourceManager resourceManager,
            List<PreparableReloadListener> listeners,
            Executor backgroundExecutor,
            Executor gameExecutor,
            CompletableFuture<Unit> alsoWaitedFor,
            boolean profiled,
            CallbackInfoReturnable<ReloadInstance> cir
    ) {
        long[] ctx = oalgo$reloadCtx.get();
        oalgo$reloadCtx.remove();
        ReloadInstance instance = cir.getReturnValue();
        if (ctx != null && instance != null) {
            int id = (int) ctx[0];
            long start = ctx[1];
            instance.done().whenComplete((v, err) -> StartupProfiler.recordReloadDone(id, System.nanoTime() - start));
        }
    }
}
