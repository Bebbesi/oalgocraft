package com.oalgocraft.client.mixin;

import com.oalgocraft.client.render.VulkanMailboxSwapchainHelper;
import java.nio.LongBuffer;
import org.lwjgl.vulkan.VkAllocationCallbacks;
import org.lwjgl.vulkan.VkDevice;
import org.lwjgl.vulkan.VkSwapchainCreateInfoKHR;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Redirect;

/**
 * Intercepts {@code VulkanGpuSurface.configure} swapchain creation to boost
 * {@code VK_PRESENT_MODE_MAILBOX_KHR} {@code minImageCount} from 3 to 4 (clamped to driver max).
 */
@Mixin(targets = "com.mojang.renderpearl.backend.vulkan.VulkanGpuSurface", remap = false)
public abstract class VulkanGpuSurfaceMixin {
    @Redirect(
            method = "configure",
            at = @At(
                    value = "INVOKE",
                    target = "Lorg/lwjgl/vulkan/KHRSwapchain;vkCreateSwapchainKHR(Lorg/lwjgl/vulkan/VkDevice;Lorg/lwjgl/vulkan/VkSwapchainCreateInfoKHR;Lorg/lwjgl/vulkan/VkAllocationCallbacks;Ljava/nio/LongBuffer;)I"),
            remap = false)
    private int oalgocraft$boostMailboxSwapchainImages(
            VkDevice vkDevice,
            VkSwapchainCreateInfoKHR createInfo,
            VkAllocationCallbacks allocator,
            LongBuffer pSwapchain) {
        return VulkanMailboxSwapchainHelper.createSwapchain(vkDevice, createInfo, allocator, pSwapchain);
    }
}
