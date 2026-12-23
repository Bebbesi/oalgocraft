package com.oalgocraft.core.mixin;

import com.mojang.datafixers.DSL;
import com.mojang.datafixers.DataFixer;
import com.mojang.datafixers.DataFixerBuilder;
import com.oalgocraft.core.perf.LazyDataFixer;
import com.oalgocraft.core.perf.OalgoPerfFlags;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import net.minecraft.SharedConstants;
import net.minecraft.util.datafix.DataFixers;
import net.minecraft.util.filefix.FileFixerUpper;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.gen.Invoker;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.Redirect;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Defers MC 26.4 {@link DataFixers} schema compilation behind a {@link java.lang.ref.SoftReference}
 * so normal MC 26.4 boot and steady-state gameplay avoid holding ~380-500 MB of DFU schema objects
 * in permanent Old-Gen on both client and dedicated server while preserving 100% vanilla-exact
 * legacy world/NBT migration on demand.
 */
@Mixin(DataFixers.class)
public abstract class DataFixersMixin {
    @Shadow
    private static DataFixerBuilder.Result DATA_FIXER;

    @Invoker("addFixers")
    private static void oalgocraft$invokeAddFixers(
            DataFixerBuilder fixerBuilder, FileFixerUpper.Builder fileFixerBuilder) {
        throw new AssertionError();
    }

    @Redirect(
            method = "<clinit>",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/util/datafix/DataFixers;addFixers(Lcom/mojang/datafixers/DataFixerBuilder;Lnet/minecraft/util/filefix/FileFixerUpper$Builder;)V"))
    private static void oalgocraft$skipEagerAddFixers(
            DataFixerBuilder fixerBuilder, FileFixerUpper.Builder fileFixerBuilder) {
        if (!OalgoPerfFlags.LAZY_DFU) {
            oalgocraft$invokeAddFixers(fixerBuilder, fileFixerBuilder);
        }
    }

    @Inject(method = "getDataFixer", at = @At("HEAD"), cancellable = true)
    private static void oalgocraft$lazyGetDataFixer(CallbackInfoReturnable<DataFixer> cir) {
        if (OalgoPerfFlags.LAZY_DFU) {
            cir.setReturnValue(LazyDataFixer.getProxyDataFixer(DataFixersMixin::oalgocraft$buildRealFixers));
        }
    }

    @Inject(method = "getFileFixer", at = @At("HEAD"), cancellable = true)
    private static void oalgocraft$lazyGetFileFixer(CallbackInfoReturnable<FileFixerUpper> cir) {
        if (OalgoPerfFlags.LAZY_DFU) {
            cir.setReturnValue(LazyDataFixer.getProxyFileFixer(
                    DATA_FIXER,
                    LazyDataFixer.currentDataVersionSafe(),
                    DataFixersMixin::oalgocraft$buildRealFixers));
        }
    }

    @Inject(method = "optimize", at = @At("HEAD"), cancellable = true)
    private static void oalgocraft$skipEagerOptimize(
            Set<DSL.TypeReference> references, CallbackInfoReturnable<CompletableFuture<?>> cir) {
        if (OalgoPerfFlags.LAZY_DFU) {
            cir.setReturnValue(CompletableFuture.completedFuture(null));
        }
    }

    @Unique
    private static LazyDataFixer.BuiltFixers oalgocraft$buildRealFixers() {
        int version = SharedConstants.getCurrentVersion().dataVersion().version();
        DataFixerBuilder fixerBuilder = new DataFixerBuilder(version);
        FileFixerUpper.Builder fileFixerBuilder = new FileFixerUpper.Builder(version);
        oalgocraft$invokeAddFixers(fixerBuilder, fileFixerBuilder);
        DataFixerBuilder.Result result = fixerBuilder.build();
        FileFixerUpper fileFixer = fileFixerBuilder.build(result);
        return new LazyDataFixer.BuiltFixers(result, fileFixer);
    }
}
