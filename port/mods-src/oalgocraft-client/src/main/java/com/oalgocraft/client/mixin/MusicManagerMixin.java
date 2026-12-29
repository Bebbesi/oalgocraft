package com.oalgocraft.client.mixin;

import net.minecraft.client.Minecraft;
import net.minecraft.client.sounds.MusicManager;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Delays {@link MusicManager#tick()} while a loading overlay (such as the initial resource reload
 * {@code LoadingOverlay}) is still active. On slower CPUs where initial resource reload exceeds
 * {@code STARTING_DELAY} (100 ticks / 5s), ticking {@code MusicManager} early attempts to play
 * {@code minecraft:music.menu} before {@code SoundManager} has populated its registry, emitting a
 * spurious {@code Unable to play unknown or empty soundEvent: minecraft:music.menu} WARN and
 * marking {@code music.menu} in {@code SoundEngine.alreadyHadWarning}.
 */
@Mixin(MusicManager.class)
public abstract class MusicManagerMixin {
    @Shadow
    @Final
    private Minecraft minecraft;

    @Inject(method = "tick()V", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$skipTickWhileOverlayActive(CallbackInfo ci) {
        if (this.minecraft != null
                && this.minecraft.gui != null
                && this.minecraft.gui.overlay() != null) {
            ci.cancel();
        }
    }
}
