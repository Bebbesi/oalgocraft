package com.oalgocraft.client.render;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.client.mixin.OalgoClientMixinPlugin;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

final class RenderPearlSurfaceGuardTest {

    @Test
    void closeCancellationPreventsDoubleTeardown() {
        assertFalse(RenderPearlSurfaceGuard.shouldCancelClose(false));
        assertTrue(RenderPearlSurfaceGuard.shouldCancelClose(true));
    }

    @Test
    void deviceWaitIdleRequiredOnlyWhenImageWasAcquired() {
        assertFalse(RenderPearlSurfaceGuard.shouldWaitDeviceIdleOnClose(RenderPearlSurfaceGuard.NO_CURRENT_IMAGE));
        assertTrue(RenderPearlSurfaceGuard.shouldWaitDeviceIdleOnClose(0));
        assertTrue(RenderPearlSurfaceGuard.shouldWaitDeviceIdleOnClose(2));
    }

    @Test
    void guardsHandleNullInputsQuietly() {
        RenderPearlSurfaceGuard.resetLogGateForTest();
        assertDoesNotThrow(() -> RenderPearlSurfaceGuard.waitDeviceIdleQuietly(null));
        assertDoesNotThrow(() -> RenderPearlSurfaceGuard.onClosingAcquiredSurface(null));
        assertDoesNotThrow(() -> RenderPearlSurfaceGuard.onClosingAcquiredSurface("VulkanGpuSurface"));
        assertDoesNotThrow(() -> RenderPearlSurfaceGuard.onStaleSwapchainExceptionCleared(null));
        assertDoesNotThrow(() -> RenderPearlSurfaceGuard.onStaleSwapchainExceptionCleared(
                new RuntimeException("Failed to present image, swapchain out of date")));
    }

    @Test
    void mixinsAreRegisteredClientOnlyAndGuarded() throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream("oalgocraft_client.mixins.json")) {
            assertNotNull(in, "oalgocraft_client.mixins.json must be on classpath");
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            JsonArray client = root.getAsJsonArray("client");
            assertNotNull(client);
            boolean hasFrontend = false;
            boolean hasVulkan = false;
            for (var el : client) {
                String name = el.getAsString();
                if ("FrontendGpuSurfaceMixin".equals(name)) {
                    hasFrontend = true;
                } else if ("VulkanGpuSurfaceMixin".equals(name)) {
                    hasVulkan = true;
                }
            }
            assertTrue(hasFrontend, "FrontendGpuSurfaceMixin must be registered in client mixins");
            assertTrue(hasVulkan, "VulkanGpuSurfaceMixin must be registered in client mixins");
        }

        assertTrue(OalgoClientMixinPlugin.shouldApplyMixin(
                "com.mojang.renderpearl.frontend.FrontendGpuSurface",
                "com.oalgocraft.client.mixin.FrontendGpuSurfaceMixin",
                "com.mojang.renderpearl.frontend.FrontendGpuSurface"::equals));
        assertFalse(OalgoClientMixinPlugin.shouldApplyMixin(
                "com.mojang.renderpearl.frontend.FrontendGpuSurface",
                "com.oalgocraft.client.mixin.FrontendGpuSurfaceMixin",
                ignored -> false));
    }

    @Test
    void mixinBytecodeWiresShutdownAndSwapchainGuards() throws Exception {
        List<String> frontendMethods = readDeclaredMethods("com/oalgocraft/client/mixin/FrontendGpuSurfaceMixin");
        assertTrue(frontendMethods.contains("oalgocraft$guardCloseWhileAcquired"),
                "FrontendGpuSurfaceMixin must define close guard injector");

        List<String> vulkanMethods = readDeclaredMethods("com/oalgocraft/client/mixin/VulkanGpuSurfaceMixin");
        assertTrue(vulkanMethods.contains("oalgocraft$boostMailboxSwapchainImages"),
                "VulkanGpuSurfaceMixin must preserve MAILBOX minImageCount boost");
        assertTrue(vulkanMethods.contains("oalgocraft$clearStaleSwapchainException"),
                "VulkanGpuSurfaceMixin must clear stale eatenException in destroySwapchain");
        assertTrue(vulkanMethods.contains("oalgocraft$waitDeviceIdleOnAcquiredClose"),
                "VulkanGpuSurfaceMixin must drain device idle on acquired close");
    }

    private static List<String> readDeclaredMethods(String internalName) throws Exception {
        try (InputStream in = RenderPearlSurfaceGuardTest.class.getClassLoader()
                .getResourceAsStream(internalName + ".class")) {
            assertNotNull(in, internalName + ".class must be readable");
            List<String> methods = new ArrayList<>();
            new ClassReader(in.readAllBytes()).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                    methods.add(name);
                    return null;
                }
            }, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES);
            return methods;
        }
    }
}
