package com.oalgocraft.client.render;

import com.oalgocraft.client.util.PotatoMode;
import java.nio.LongBuffer;
import org.lwjgl.system.MemoryStack;
import org.lwjgl.vulkan.KHRSurface;
import org.lwjgl.vulkan.KHRSwapchain;
import org.lwjgl.vulkan.VkAllocationCallbacks;
import org.lwjgl.vulkan.VkDevice;
import org.lwjgl.vulkan.VkSurfaceCapabilitiesKHR;
import org.lwjgl.vulkan.VkSwapchainCreateInfoKHR;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Boosts Vulkan {@code VK_PRESENT_MODE_MAILBOX_KHR} swapchain {@code minImageCount} from vanilla's
 * hardcoded {@code 3} to {@code 4} (clamped to {@code VkSurfaceCapabilitiesKHR.maxImageCount}),
 * preventing {@code vkAcquireNextImageKHR} stalls with MC 26.4's 2 frames-in-flight pipeline.
 *
 * <p>Adapted from {@code MrErenK/vulkan-mailbox-fix} (CC0 1.0 Universal). Configurable via
 * {@code -Doalgocraft.vulkan.mailboxImages=<N>} ({@code 0} disables).
 */
public final class VulkanMailboxSwapchainHelper {
    public static final String PROPERTY_NAME = "oalgocraft.vulkan.mailboxImages";
    public static final int DEFAULT_TARGET_IMAGES = 4;
    static final int VK_PRESENT_MODE_IMMEDIATE_KHR = 0;
    static final int VK_PRESENT_MODE_MAILBOX_KHR = 1;
    static final int VK_PRESENT_MODE_FIFO_KHR = 2;
    static final int VK_PRESENT_MODE_FIFO_RELAXED_KHR = 3;

    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft-vulkan");
    private static final int TARGET_MAILBOX_IMAGES = resolveTargetImages(System.getProperty(PROPERTY_NAME));

    private VulkanMailboxSwapchainHelper() {}

    static int resolveTargetImages(String rawProperty) {
        if (rawProperty == null || rawProperty.isBlank()) {
            return DEFAULT_TARGET_IMAGES;
        }
        String trimmed = rawProperty.trim();
        if ("false".equalsIgnoreCase(trimmed) || "off".equalsIgnoreCase(trimmed)) {
            return 0;
        }
        try {
            return Math.max(0, Integer.parseInt(trimmed));
        } catch (NumberFormatException e) {
            LOGGER.warn("Invalid -D{}='{}', falling back to {}", PROPERTY_NAME, rawProperty, DEFAULT_TARGET_IMAGES);
            return DEFAULT_TARGET_IMAGES;
        }
    }

    /**
     * Pure calculation of the effective swapchain {@code minImageCount}.
     *
     * @param presentMode   Vulkan present mode ({@link KHRSurface#VK_PRESENT_MODE_MAILBOX_KHR}, etc.)
     * @param currentMin    vanilla-requested {@code minImageCount}
     * @param desired       target image count for MAILBOX ({@code <= 0} disables)
     * @param maxImageCount driver-reported {@code VkSurfaceCapabilitiesKHR.maxImageCount} ({@code 0} = no upper limit)
     * @return boosted image count, or {@code currentMin} when no change should be made
     */
    public static int computeTargetImageCount(int presentMode, int currentMin, int desired, int maxImageCount) {
        if (desired <= 0 || presentMode != VK_PRESENT_MODE_MAILBOX_KHR) {
            return currentMin;
        }
        if (currentMin >= desired) {
            return currentMin;
        }
        int target = desired;
        if (maxImageCount > 0 && target > maxImageCount) {
            target = maxImageCount;
        }
        return Math.max(currentMin, target);
    }

    static int computeTargetImageCount(
            int surfaceCapsStatus, int presentMode, int currentMin, int desired, int maxImageCount) {
        if (surfaceCapsStatus != 0) {
            return currentMin;
        }
        return computeTargetImageCount(presentMode, currentMin, desired, maxImageCount);
    }

    /**
     * Adjusts {@code createInfo.minImageCount} in place for {@code VK_PRESENT_MODE_MAILBOX_KHR}
     * before swapchain creation. Null-safe and no-op in Potato Mode or when disabled.
     */
    public static void prepareSwapchainCreateInfo(VkDevice vkDevice, VkSwapchainCreateInfoKHR createInfo) {
        if (vkDevice == null || createInfo == null) {
            return;
        }
        int desired = PotatoMode.isEnabled() ? 0 : TARGET_MAILBOX_IMAGES;
        if (desired > 0 && createInfo.presentMode() == KHRSurface.VK_PRESENT_MODE_MAILBOX_KHR) {
            int currentMin = createInfo.minImageCount();
            if (currentMin < desired) {
                int status;
                int maxImages = 0;
                try (MemoryStack stack = MemoryStack.stackPush()) {
                    VkSurfaceCapabilitiesKHR caps = VkSurfaceCapabilitiesKHR.calloc(stack);
                    status = KHRSurface.vkGetPhysicalDeviceSurfaceCapabilitiesKHR(
                            vkDevice.getPhysicalDevice(),
                            createInfo.surface(),
                            caps);
                    if (status == 0) {
                        maxImages = caps.maxImageCount();
                    }
                }
                int target = computeTargetImageCount(status, createInfo.presentMode(), currentMin, desired, maxImages);
                if (target > currentMin) {
                    createInfo.minImageCount(target);
                    LOGGER.info(
                            "[oalgocraft-vulkan] Boosted MAILBOX swapchain minImageCount: {} -> {} (max={})",
                            currentMin,
                            target,
                            maxImages == 0 ? "unbounded" : maxImages);
                }
            }
        }
    }

    public static int createSwapchain(
            VkDevice vkDevice,
            VkSwapchainCreateInfoKHR createInfo,
            VkAllocationCallbacks allocator,
            LongBuffer pSwapchain) {
        prepareSwapchainCreateInfo(vkDevice, createInfo);
        return KHRSwapchain.vkCreateSwapchainKHR(vkDevice, createInfo, allocator, pSwapchain);
    }
}
