package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.mojang.renderpearl.api.device.SurfaceException;
import com.mojang.renderpearl.backend.vulkan.VulkanDevice;
import com.oalgocraft.client.render.RenderPearlSurfaceGuard;
import com.oalgocraft.client.render.VulkanMailboxSwapchainHelper;
import java.nio.LongBuffer;
import org.lwjgl.vulkan.VkAllocationCallbacks;
import org.lwjgl.vulkan.VkDevice;
import org.lwjgl.vulkan.VkSwapchainCreateInfoKHR;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Intercepts {@code VulkanGpuSurface} to:
 * <ol>
 *   <li>Boost {@code VK_PRESENT_MODE_MAILBOX_KHR} {@code minImageCount} from 3 to 4 (clamped to
 *       driver max) in {@code configure}.</li>
 *   <li>Clear stale deferred {@code eatenException} and {@code currentImageIndex} whenever
 *       {@code destroySwapchain()} rebuilds/destroys the swapchain, preventing a stale
 *       {@code SurfaceException: Failed to present image, swapchain out of date} from firing on
 *       the immediately following {@code acquireNextTexture()} of a freshly configured swapchain.</li>
 *   <li>Wait for {@code vkDeviceWaitIdle} in {@code close()} if a swapchain image was acquired and
 *       never presented before shutdown teardown.</li>
 * </ol>
 */
@Mixin(targets = "com.mojang.renderpearl.backend.vulkan.VulkanGpuSurface", remap = false)
public abstract class VulkanGpuSurfaceMixin {
    @Shadow
    @Final
    private VulkanDevice device;

    @Shadow
    private int currentImageIndex;

    @Shadow
    private SurfaceException eatenException;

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

    @Inject(method = "destroySwapchain()V", at = @At("TAIL"), remap = false)
    private void oalgocraft$clearStaleSwapchainException(CallbackInfo ci) {
        if (this.eatenException != null) {
            RenderPearlSurfaceGuard.onStaleSwapchainExceptionCleared(this.eatenException);
            this.eatenException = null;
        }
        this.currentImageIndex = RenderPearlSurfaceGuard.NO_CURRENT_IMAGE;
    }

    @Inject(method = "close()V", at = @At("HEAD"), remap = false)
    private void oalgocraft$waitDeviceIdleOnAcquiredClose(CallbackInfo ci) {
        if (RenderPearlSurfaceGuard.shouldWaitDeviceIdleOnClose(this.currentImageIndex)) {
            RenderPearlSurfaceGuard.waitDeviceIdleQuietly(this.device != null ? this.device.vkDevice() : null);
            this.currentImageIndex = RenderPearlSurfaceGuard.NO_CURRENT_IMAGE;
        }
        this.eatenException = null;
    }
}
