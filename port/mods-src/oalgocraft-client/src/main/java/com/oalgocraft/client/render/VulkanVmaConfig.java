package com.oalgocraft.client.render;

import org.lwjgl.util.vma.VmaAllocatorCreateInfo;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Tunes Vulkan Memory Allocator (VMA) {@code preferredLargeHeapBlockSize} inside RenderPearl's
 * {@code VulkanBackend.createVma} from VMA's hardcoded 256 MiB default down to 64 MiB.
 *
 * <p>With 256 MiB slabs, transient boot atlas uploads, Iris shader F8 toggles, and dimension
 * transitions can pin partially-empty 256 MiB {@code VkDeviceMemory} blocks in dedicated VRAM
 * indefinitely. Using 64 MiB slabs cuts worst-case block slack 4x while also promoting large
 * {@code >= 64 MiB} resources (atlases, PBR maps, shadow targets, Sodium arenas) to exact-sized
 * dedicated allocations that reclaim 100% cleanly on destroy.
 *
 * <p>Configurable via {@code -Doalgocraft.client.vmaBlockSizeMb=<N>} ({@code 0}/{@code off}
 * restores vanilla VMA's 256 MiB default; non-zero values are clamped to {@code [16, 256]} MiB).
 */
public final class VulkanVmaConfig {
    public static final String PROPERTY_NAME = "oalgocraft.client.vmaBlockSizeMb";
    public static final int DEFAULT_BLOCK_SIZE_MB = 64;
    public static final int MIN_BLOCK_SIZE_MB = 16;
    public static final int MAX_BLOCK_SIZE_MB = 256;
    private static final long BYTES_PER_MIB = 1024L * 1024L;

    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft-vulkan");
    private static final long CONFIGURED_BLOCK_SIZE_BYTES =
            resolveBlockSizeBytes(System.getProperty(PROPERTY_NAME));

    private VulkanVmaConfig() {}

    static long resolveBlockSizeBytes(String rawProperty) {
        if (rawProperty == null || rawProperty.isBlank()) {
            return DEFAULT_BLOCK_SIZE_MB * BYTES_PER_MIB;
        }
        String trimmed = rawProperty.trim();
        if ("0".equals(trimmed)
                || "false".equalsIgnoreCase(trimmed)
                || "off".equalsIgnoreCase(trimmed)) {
            return 0L;
        }
        try {
            int mb = Integer.parseInt(trimmed);
            if (mb <= 0) {
                return 0L;
            }
            int clamped = Math.clamp(mb, MIN_BLOCK_SIZE_MB, MAX_BLOCK_SIZE_MB);
            return clamped * BYTES_PER_MIB;
        } catch (NumberFormatException e) {
            LOGGER.warn(
                    "[oalgocraft-vulkan] Invalid -D{}='{}', falling back to {} MiB",
                    PROPERTY_NAME,
                    rawProperty,
                    DEFAULT_BLOCK_SIZE_MB);
            return DEFAULT_BLOCK_SIZE_MB * BYTES_PER_MIB;
        }
    }

    public static long configuredBlockSizeBytes() {
        return CONFIGURED_BLOCK_SIZE_BYTES;
    }

    /**
     * Applies {@code preferredLargeHeapBlockSize} to {@code createInfo} before
     * {@code Vma.vmaCreateAllocator} runs when vanilla left it unset ({@code 0}).
     */
    public static void configureAllocatorCreateInfo(VmaAllocatorCreateInfo createInfo) {
        configureAllocatorCreateInfo(createInfo, CONFIGURED_BLOCK_SIZE_BYTES);
    }

    static void configureAllocatorCreateInfo(VmaAllocatorCreateInfo createInfo, long blockSizeBytes) {
        if (createInfo == null || blockSizeBytes <= 0L) {
            return;
        }
        long existing = createInfo.preferredLargeHeapBlockSize();
        if (existing != 0L) {
            return;
        }
        createInfo.preferredLargeHeapBlockSize(blockSizeBytes);
        LOGGER.info(
                "[oalgocraft-vulkan] Configured VMA preferredLargeHeapBlockSize={} MiB (vanilla default 256 MiB)",
                blockSizeBytes / BYTES_PER_MIB);
    }
}
