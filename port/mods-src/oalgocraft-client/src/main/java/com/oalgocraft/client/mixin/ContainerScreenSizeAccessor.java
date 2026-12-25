package com.oalgocraft.client.mixin;

import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Mutable;
import org.spongepowered.asm.mixin.gen.Accessor;

/** Minecraft 26.4 made the size of a container screen final; {@link ModularGuiContainerMixin} has to set it. */
@Mixin(AbstractContainerScreen.class)
public interface ContainerScreenSizeAccessor {
    @Mutable
    @Accessor("imageWidth")
    void oalgocraft$setImageWidth(int width);

    @Mutable
    @Accessor("imageHeight")
    void oalgocraft$setImageHeight(int height);
}
