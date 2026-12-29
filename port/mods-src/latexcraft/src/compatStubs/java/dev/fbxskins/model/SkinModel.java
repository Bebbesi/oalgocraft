package dev.fbxskins.model;

import java.util.List;
import org.joml.Vector3f;

public final class SkinModel {
    public static final float GROUND = 1.501F;
    public static final int INFLUENCES = 4;
    public static final int VERTEX_FLOATS = 8;

    public final int[] parents;
    public final float[] pivots;
    public final int[] roles;
    public final float[] vertices;
    public final short[] boneIndices;
    public final float[] boneWeights;
    public final List<Part> parts;
    public final List<byte[]> textures;
    public final boolean fullBody;
    public final boolean onHead;
    public final Extras extras;

    private SkinModel() {
        throw new UnsupportedOperationException("compileOnly stub");
    }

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
