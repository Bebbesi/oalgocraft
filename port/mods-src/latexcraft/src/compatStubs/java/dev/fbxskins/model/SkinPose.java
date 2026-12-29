package dev.fbxskins.model;

import org.joml.Matrix4f;

public final class SkinPose {
    public final float[] matrices;
    public final Matrix4f leftHand;
    public final Matrix4f rightHand;
    public final boolean hasLeftHand;
    public final boolean hasRightHand;

    private SkinPose() {
        throw new UnsupportedOperationException("compileOnly stub");
    }
}
