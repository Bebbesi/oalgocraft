package com.oalgocraft.client.mixin;

import com.oalgocraft.client.jei.JeiAsyncPacer;
import java.util.function.Consumer;
import mezz.jei.library.load.PluginCaller;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.ModifyVariable;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Paces heavy JEI plugin startup callbacks when running on the background
 * {@code JEI-AsyncStart} thread on low-core PCs (&lt;= 8 logical cores),
 * preventing world-join starvation during heavy recipe/ingredient indexing.
 */
@Mixin(value = PluginCaller.class, remap = false)
public abstract class JeiPluginCallerPaceMixin {
    @SuppressWarnings({"unchecked", "rawtypes"})
    @ModifyVariable(method = "callOnPlugins", at = @At("HEAD"), argsOnly = true, ordinal = 0, require = 0)
    private static Consumer oalgo$wrapPluginConsumer(Consumer func, String title) {
        return JeiAsyncPacer.wrapPluginConsumer(title, func);
    }

    @Inject(method = "callOnPlugins", at = @At("RETURN"), require = 0)
    private static void oalgo$paceAfterPhase(CallbackInfo ci) {
        JeiAsyncPacer.paceBetweenPhasesIfAsync();
    }
}
