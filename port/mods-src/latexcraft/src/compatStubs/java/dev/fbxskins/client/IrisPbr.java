package dev.fbxskins.client;

import com.mojang.renderpearl.api.textures.GpuTexture;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.resources.Identifier;

public final class IrisPbr {
    private IrisPbr() {
    }

    public static boolean isShaderPackInUse() {
        return false;
    }

    public static boolean isShadowPass() {
        return false;
    }

    public static boolean isRenderingLevelWithShaders() {
        return false;
    }

    public static boolean supportsTrianglePipelines() {
        return false;
    }

    public static RenderType irisCutout(Identifier texture, boolean culling) {
        return null;
    }

    public static RenderType irisTranslucent(Identifier texture, boolean culling) {
        return null;
    }

    public static void track(GpuTexture texture, PbrKey key) {
    }

    public static void release(GpuTexture texture) {
    }

    public record PbrKey(byte[] normalPng, byte[] specularPng) {
    }
}
