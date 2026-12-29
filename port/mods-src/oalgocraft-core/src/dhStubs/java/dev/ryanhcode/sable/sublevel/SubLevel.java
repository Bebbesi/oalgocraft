package dev.ryanhcode.sable.sublevel;

import dev.ryanhcode.sable.companion.math.BoundingBox3dc;
import dev.ryanhcode.sable.companion.math.Pose3d;
import dev.ryanhcode.sable.sublevel.plot.LevelPlot;
import java.util.UUID;

public abstract class SubLevel {
    public Pose3d logicalPose() {
        throw new UnsupportedOperationException("stub");
    }

    public BoundingBox3dc boundingBox() {
        throw new UnsupportedOperationException("stub");
    }

    public LevelPlot getPlot() {
        throw new UnsupportedOperationException("stub");
    }

    public boolean isRemoved() {
        throw new UnsupportedOperationException("stub");
    }

    public UUID getUniqueId() {
        throw new UnsupportedOperationException("stub");
    }
}
