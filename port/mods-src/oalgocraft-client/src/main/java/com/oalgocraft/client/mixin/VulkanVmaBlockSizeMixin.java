package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.client.render.VulkanVmaConfig;
import org.lwjgl.PointerBuffer;
import org.lwjgl.util.vma.VmaAllocatorCreateInfo;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Intercepts {@code VulkanBackend.createVma} to cap VMA's {@code preferredLargeHeapBlockSize} to
 * 64 MiB (configurable via {@code -Doalgocraft.client.vmaBlockSizeMb=64}) instead of VMA's 256 MiB
 * default, reducing dedicated VRAM slab fragmentation and improving memory reclamation on shader
 * toggles and dimension changes.
 */
@Mixin(targets = "com.mojang.renderpearl.backend.vulkan.VulkanBackend", remap = false)
public abstract class VulkanVmaBlockSizeMixin {
    @WrapOperation(
            method = "createVma(Lorg/lwjgl/vulkan/VkDevice;)J",
            at = @At(
                    value = "INVOKE",
                    target = "Lorg/lwjgl/util/vma/Vma;vmaCreateAllocator(Lorg/lwjgl/util/vma/VmaAllocatorCreateInfo;Lorg/lwjgl/PointerBuffer;)I"),
            remap = false)
    private static int oalgocraft$configureVmaBlockSize(
            VmaAllocatorCreateInfo createInfo,
            PointerBuffer pAllocator,
            Operation<Integer> original) {
        VulkanVmaConfig.configureAllocatorCreateInfo(createInfo);
        return original.call(createInfo, pAllocator);
    }
}
