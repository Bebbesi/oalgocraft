package com.oalgocraft.core.mixin;

import net.minecraft.server.packs.PackType;
import net.minecraft.server.packs.resources.ReloadableResourceManager;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/**
 * Exposes {@link ReloadableResourceManager}'s {@code type} field so {@code TagModelCache} can
 * distinguish {@link PackType#CLIENT_RESOURCES} from {@link PackType#SERVER_DATA} in O(1).
 */
@Mixin(ReloadableResourceManager.class)
public interface ReloadableResourceManagerAccessor {
    @Accessor("type")
    PackType oalgo$getPackType();
}
