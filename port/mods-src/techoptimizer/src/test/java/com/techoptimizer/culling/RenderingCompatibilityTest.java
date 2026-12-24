package com.techoptimizer.culling;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.techoptimizer.compat.RenderingCompatibility;
import java.util.Set;
import org.junit.jupiter.api.Test;

class RenderingCompatibilityTest {

    @Test
    void detectsNativeVulkanWhenNoModOverrides() {
        RenderingCompatibility compat = new RenderingCompatibility(modId -> false);

        assertTrue(compat.isNativeVulkanPipeline());
        assertEquals(RenderingCompatibility.RenderBackend.NATIVE_VULKAN, compat.getActiveBackend());
        assertFalse(compat.isShaderModActive());
        assertFalse(compat.isInstancingModActive());
        assertTrue(compat.canUseOcclusionCulling());
    }

    @Test
    void detectsSodiumIrisAndFlywheelFlagsSafely() {
        Set<String> loaded = Set.of(
            RenderingCompatibility.MOD_SODIUM,
            RenderingCompatibility.MOD_IRIS,
            RenderingCompatibility.MOD_FLYWHEEL
        );
        RenderingCompatibility compat = new RenderingCompatibility(loaded::contains);

        assertTrue(compat.isSodiumLoaded());
        assertTrue(compat.isIrisLoaded());
        assertTrue(compat.isFlywheelLoaded());
        assertFalse(compat.isEmbeddiumLoaded());
        assertFalse(compat.isOculusLoaded());
        assertFalse(compat.isVulkanModLoaded());

        assertEquals(RenderingCompatibility.RenderBackend.SODIUM_COMPAT, compat.getActiveBackend());
        assertTrue(compat.isShaderModActive());
        assertTrue(compat.shouldUseConservativeFrustumForShaders());
        assertTrue(compat.shouldBypassAnimationForInstancing("create", "create:cogwheel"));
        assertFalse(compat.shouldBypassAnimationForInstancing("mekanism", "mekanism:enrichment_chamber"));
    }

    @Test
    void detectsVulkanModBackend() {
        RenderingCompatibility compat = new RenderingCompatibility(RenderingCompatibility.MOD_VULKANMOD::equals);

        assertTrue(compat.isVulkanModLoaded());
        assertFalse(compat.isNativeVulkanPipeline());
        assertEquals(RenderingCompatibility.RenderBackend.VULKAN_MOD, compat.getActiveBackend());
        assertTrue(compat.canUseOcclusionCulling());
    }

    @Test
    void detectsRadianteAsShaderModForConservativeFrustum() {
        RenderingCompatibility compat = new RenderingCompatibility(RenderingCompatibility.MOD_RADIANTE::equals);

        assertTrue(compat.isRadianteLoaded());
        assertTrue(compat.isShaderModActive());
        assertTrue(compat.shouldUseConservativeFrustumForShaders());
        assertTrue(compat.isNativeVulkanPipeline());
        assertTrue(compat.getDetectedMods().get(RenderingCompatibility.MOD_RADIANTE));
        assertTrue(compat.getCompatibilitySummary().contains("Radiante"));
    }

    @Test
    void draconicMultiblockVisualsAreNeverOptimized() {
        RenderingCompatibility compat = new RenderingCompatibility(modId -> false);
        assertTrue(compat.shouldBypassBlockEntityOptimization("draconicevolution", "draconicevolution:reactor_core"));
        assertTrue(compat.shouldBypassBlockEntityOptimization("draconicevolution", "draconicevolution:storage_core"));
        assertFalse(compat.shouldBypassBlockEntityOptimization("draconicevolution", "draconicevolution:generator"));
        assertFalse(compat.shouldBypassBlockEntityOptimization("mekanism", "mekanism:enrichment_chamber"));
    }
}
