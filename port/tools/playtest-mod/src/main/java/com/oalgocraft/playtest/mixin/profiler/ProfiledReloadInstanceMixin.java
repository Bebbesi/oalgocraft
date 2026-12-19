package com.oalgocraft.playtest.mixin.profiler;

import com.oalgocraft.playtest.StartupProfiler;
import java.util.List;
import net.minecraft.server.packs.resources.ProfiledReloadInstance;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(ProfiledReloadInstance.class)
public abstract class ProfiledReloadInstanceMixin {
    @Inject(method = "finish", at = @At("HEAD"))
    private void oalgo$onFinish(
            List<ProfiledReloadInstance.State> datapoints,
            CallbackInfoReturnable<List<ProfiledReloadInstance.State>> cir
    ) {
        StartupProfiler.recordProfiledStates(datapoints);
    }
}
