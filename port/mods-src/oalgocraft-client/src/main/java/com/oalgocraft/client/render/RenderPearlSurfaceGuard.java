package com.oalgocraft.client.render;

import java.util.concurrent.atomic.AtomicBoolean;
import org.lwjgl.vulkan.VK12;
import org.lwjgl.vulkan.VkDevice;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Defensive lifecycle helpers for RenderPearl's {@code FrontendGpuSurface} and
 * {@code VulkanGpuSurface}.
 *
 * <p>Addresses two MC 26.4 Vulkan surface races:
 * <ol>
 *   <li>Closing {@code FrontendGpuSurface} while a swapchain image is still acquired (for example
 *       when unwinding from a mid-frame crash or {@code Minecraft.exitWorldAndClose()}) throws
 *       {@code IllegalStateException: Cannot close a surface while it is acquired}, aborting
 *       {@code RenderSystem.shutdownRenderer()} and masking the shutdown with a secondary crash.</li>
 *   <li>When {@code VulkanGpuSurface.present()} receives {@code VK_ERROR_OUT_OF_DATE_KHR}, it
 *       stores a deferred {@code SurfaceException} in {@code eatenException} and flags the
 *       swapchain suboptimal/out-of-date. On the next frame {@code Minecraft.renderFrame()} calls
 *       {@code configure()} which recreates the swapchain via {@code destroySwapchain()}, but
 *       vanilla fails to clear {@code eatenException}, causing the immediately following
 *       {@code acquireNextTexture()} on the fresh swapchain to throw the stale present failure.</li>
 * </ol>
 */
public final class RenderPearlSurfaceGuard {
    public static final int NO_CURRENT_IMAGE = -1;

    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft-vulkan");
    private static final AtomicBoolean LOGGED_ACQUIRED_CLOSE = new AtomicBoolean(false);

    private RenderPearlSurfaceGuard() {}

    /**
     * Returns {@code true} when a surface {@code close()} call is redundant and must be cancelled
     * to prevent native double-free of Vulkan semaphores / {@code VkSurfaceKHR}.
     */
    public static boolean shouldCancelClose(boolean alreadyClosed) {
        return alreadyClosed;
    }

    /**
     * Returns {@code true} when {@code VulkanGpuSurface.close()} is invoked while an acquired
     * swapchain image has not been presented, meaning {@code vkDeviceWaitIdle} must drain any
     * pending acquire semaphore signal before semaphore and swapchain teardown.
     */
    public static boolean shouldWaitDeviceIdleOnClose(int currentImageIndex) {
        return currentImageIndex != NO_CURRENT_IMAGE;
    }

    /**
     * Logs a single warning when closing a surface that still has an acquired swapchain image.
     */
    public static void onClosingAcquiredSurface(String backendName) {
        if (LOGGED_ACQUIRED_CLOSE.compareAndSet(false, true)) {
            LOGGER.warn(
                    "[oalgocraft-vulkan] Closing GPU surface ({}) while a swapchain image is still acquired; "
                            + "releasing acquired state before backend teardown",
                    backendName == null || backendName.isBlank() ? "unknown" : backendName);
        }
    }

    /**
     * Logs at DEBUG when clearing a stale deferred {@code SurfaceException} during swapchain
     * destruction/recreation.
     */
    public static void onStaleSwapchainExceptionCleared(Throwable staleException) {
        if (staleException != null) {
            LOGGER.debug(
                    "[oalgocraft-vulkan] Cleared stale deferred swapchain exception during swapchain recreation: {}",
                    staleException.getMessage());
        }
    }

    /**
     * Calls {@code vkDeviceWaitIdle} safely during shutdown teardown so pending presentation-engine
     * acquire semaphore operations finish before {@code vkDestroySemaphore} / {@code vkDestroySwapchainKHR}.
     * Never throws even if the Vulkan device is already lost or torn down.
     */
    public static void waitDeviceIdleQuietly(VkDevice vkDevice) {
        if (vkDevice == null) {
            return;
        }
        try {
            VK12.vkDeviceWaitIdle(vkDevice);
        } catch (Throwable t) {
            LOGGER.debug("[oalgocraft-vulkan] Ignoring vkDeviceWaitIdle failure during surface close: {}", t.toString());
        }
    }

    static void resetLogGateForTest() {
        LOGGED_ACQUIRED_CLOSE.set(false);
    }
}
