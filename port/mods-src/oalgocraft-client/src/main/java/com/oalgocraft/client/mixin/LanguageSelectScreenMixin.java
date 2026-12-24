package com.oalgocraft.client.mixin;

import com.oalgocraft.client.render.FastLanguageReloader;
import java.util.concurrent.CompletableFuture;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.options.LanguageSelectScreen;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Redirect;

/**
 * Replaces the full {@link Minecraft#reloadResourcePacks()} triggered on language selection with
 * {@link FastLanguageReloader#reloadLanguageOrFull(Minecraft)} (~55ms instead of ~30s).
 */
@Mixin(LanguageSelectScreen.class)
public abstract class LanguageSelectScreenMixin {
    @Redirect(
            method = "onDone",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/Minecraft;reloadResourcePacks()Ljava/util/concurrent/CompletableFuture;"))
    private CompletableFuture<Void> oalgocraft$fastLanguageReload(Minecraft instance) {
        return FastLanguageReloader.reloadLanguageOrFull(instance);
    }
}
