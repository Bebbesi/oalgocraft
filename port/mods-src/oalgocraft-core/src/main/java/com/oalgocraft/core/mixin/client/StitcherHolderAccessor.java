package com.oalgocraft.core.mixin.client;

import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Invoker;

@Mixin(targets = "net.minecraft.client.renderer.texture.Stitcher$Holder")
public interface StitcherHolderAccessor {
    @Invoker("width")
    int oalgocraft$width();

    @Invoker("height")
    int oalgocraft$height();
}
