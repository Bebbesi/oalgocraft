package dev.fbxskins.model;

import java.util.List;
import org.joml.Vector3f;

public final class SkinModel {
    public static final float GROUND = 0.0F;
    public static final int INFLUENCES = 4;
    public static final int VERTEX_FLOATS = 8;

    public final int[] parents = null;
    public final float[] pivots = null;
    public final int[] roles = null;
    public final float[] vertices = null;
    public final short[] boneIndices = null;
    public final float[] boneWeights = null;
    public final List<Part> parts = null;
    public final List<byte[]> textures = null;
    public final boolean fullBody = false;
    public final boolean onHead = false;
    public final Extras extras = null;

    public int boneCount() {
        return 0;
    }

    public int vertexCount() {
        return 0;
    }

    public int quadCount() {
        return 0;
    }

    public int bone(Role role) {
        return -1;
    }

    public BoneKind kind(int bone) {
        return BoneKind.NONE;
    }

    public Vector3f pivot(int bone, Vector3f out) {
        return out;
    }

    public boolean[] subtree(int bone) {
        return new boolean[0];
    }

    public record Part(
            int texture,
            int color,
            boolean translucent,
            Object shading,
            int firstVertex,
            int vertexCount,
            int[] quads
    ) {
    }

    public record Extras(
            byte[] kinds,
            float[] tips,
            int[] blinkVertices,
            float[] blinkOffsets,
            int[] mouthVertices,
            float[] mouthOffsets
    ) {
    }
}
