package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.client.render.VulkanMailboxSwapchainHelper;
import java.nio.LongBuffer;
import org.lwjgl.vulkan.VkAllocationCallbacks;
import org.lwjgl.vulkan.VkDevice;
import org.lwjgl.vulkan.VkSwapchainCreateInfoKHR;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Intercepts {@code VulkanGpuSurface.configure} swapchain creation to boost
 * {@code VK_PRESENT_MODE_MAILBOX_KHR} {@code minImageCount} from 3 to 4 (clamped to driver max).
 */
@Mixin(targets = "com.mojang.renderpearl.backend.vulkan.VulkanGpuSurface", remap = false)
public abstract class VulkanGpuSurfaceMixin {
    @WrapOperation(
            method = "configure",
            at = @At(
                    value = "INVOKE",
                    target = "Lorg/lwjgl/vulkan/KHRSwapchain;vkCreateSwapchainKHR(Lorg/lwjgl/vulkan/VkDevice;Lorg/lwjgl/vulkan/VkSwapchainCreateInfoKHR;Lorg/lwjgl/vulkan/VkAllocationCallbacks;Ljava/nio/LongBuffer;)I"),
            remap = false)
    private int oalgocraft$boostMailboxSwapchainImages(
            VkDevice vkDevice,
            VkSwapchainCreateInfoKHR createInfo,
            VkAllocationCallbacks allocator,
            LongBuffer pSwapchain,
            Operation<Integer> original) {
        VulkanMailboxSwapchainHelper.prepareSwapchainCreateInfo(vkDevice, createInfo);
        return original.call(vkDevice, createInfo, allocator, pSwapchain);
    }
}
