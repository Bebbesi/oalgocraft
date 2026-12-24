package com.oalgocraft.client.mixin;

import net.minecraft.client.resources.sounds.SoundEventRegistration;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.ResourceManager;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Invoker;

@Mixin(targets = "net.minecraft.client.sounds.SoundManager$Preparations")
public interface SoundManagerPreparationsInvoker {
    @Invoker("listResources")
    void oalgo$listResources(ResourceManager resourceManager);

    @Invoker("handleRegistration")
    void oalgo$handleRegistration(Identifier eventLocation, SoundEventRegistration registration);
}
