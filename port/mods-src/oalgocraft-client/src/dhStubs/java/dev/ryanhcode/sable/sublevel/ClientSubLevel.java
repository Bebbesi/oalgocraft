package dev.ryanhcode.sable.sublevel;

import dev.ryanhcode.sable.companion.math.BoundingBox3dc;
import dev.ryanhcode.sable.companion.math.Pose3d;
import net.minecraft.client.multiplayer.ClientLevel;

public class ClientSubLevel extends SubLevel {
    @Override
    public ClientLevel getLevel() {
        throw new UnsupportedOperationException("stub");
    }

    @Override
    public BoundingBox3dc boundingBox() {
        throw new UnsupportedOperationException("stub");
    }

    @Override
    public Pose3d logicalPose() {
        throw new UnsupportedOperationException("stub");
    }

    public void tick() {
        throw new UnsupportedOperationException("stub");
    }

    public int scaleLightColor(int packedLight) {
        throw new UnsupportedOperationException("stub");
    }
}
