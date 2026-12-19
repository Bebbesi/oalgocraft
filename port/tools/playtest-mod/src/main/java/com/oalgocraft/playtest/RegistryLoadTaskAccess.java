package com.oalgocraft.playtest;

import net.minecraft.core.Registry;
import net.minecraft.resources.ResourceKey;

/** Bridge interface exposing protected {@code RegistryLoadTask.registryKey()} to profiler mixins. */
public interface RegistryLoadTaskAccess {
    ResourceKey<? extends Registry<?>> oalgo$registryKey();
}
