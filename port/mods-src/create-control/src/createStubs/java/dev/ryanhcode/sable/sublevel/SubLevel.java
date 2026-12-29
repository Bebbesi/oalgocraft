package dev.ryanhcode.sable.sublevel;

import dev.ryanhcode.sable.companion.math.BoundingBox3dc;
import dev.ryanhcode.sable.companion.math.Pose3dc;

public abstract class SubLevel {
    public Pose3dc logicalPose() {
        throw new AssertionError("stub");
    }

    public BoundingBox3dc boundingBox() {
        throw new AssertionError("stub");
    }

    public boolean isRemoved() {
        throw new AssertionError("stub");
    }
}
