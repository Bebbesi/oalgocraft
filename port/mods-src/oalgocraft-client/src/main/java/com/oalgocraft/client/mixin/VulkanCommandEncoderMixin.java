package com.oalgocraft.client.mixin;

import com.oalgocraft.client.render.VulkanSubmitTimeoutHelper;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.Constant;
import org.spongepowered.asm.mixin.injection.ModifyConstant;

/**
 * Extends the hardcoded 5s + 1s {@code vkWaitSemaphores} timeouts inside
 * {@code VulkanCommandEncoder.submit()} to avoid spurious crashes during slow cold SPIR-V
 * pipeline compilation on AMD drivers.
 */
@Mixin(targets = "com.mojang.renderpearl.backend.vulkan.VulkanCommandEncoder", remap = false)
public abstract class VulkanCommandEncoderMixin {
    @ModifyConstant(
            method = "submit()V",
            constant = @Constant(longValue = VulkanSubmitTimeoutHelper.VANILLA_PRIMARY_NANOS),
            remap = false)
    private long oalgocraft$extendPrimarySubmitTimeout(long vanillaNanos) {
        return VulkanSubmitTimeoutHelper.primaryTimeoutNanos(vanillaNanos);
    }

    @ModifyConstant(
            method = "submit()V",
            constant = @Constant(longValue = VulkanSubmitTimeoutHelper.VANILLA_RETRY_NANOS),
            remap = false)
    private long oalgocraft$extendRetrySubmitTimeout(long vanillaNanos) {
        return VulkanSubmitTimeoutHelper.retryTimeoutNanos(vanillaNanos);
    }
}
