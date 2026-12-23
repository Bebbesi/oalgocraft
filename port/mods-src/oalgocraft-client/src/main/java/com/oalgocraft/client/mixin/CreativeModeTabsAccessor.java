package com.oalgocraft.client.mixin;

import net.minecraft.world.item.CreativeModeTab;
import net.minecraft.world.item.CreativeModeTabs;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/** Exposes the parameters of the last tab build, so that they can be cleared when the player leaves a world. */
@Mixin(CreativeModeTabs.class)
public interface CreativeModeTabsAccessor {
    @Accessor("CACHED_PARAMETERS")
    static CreativeModeTab.ItemDisplayParameters oalgocraft$getCachedParameters() {
        throw new AssertionError();
    }

    @Accessor("CACHED_PARAMETERS")
    static void oalgocraft$setCachedParameters(CreativeModeTab.ItemDisplayParameters parameters) {
        throw new AssertionError();
    }
}
