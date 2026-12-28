package dev.ryanhcode.sable.companion.math;

import net.minecraft.world.phys.Vec3;
import org.joml.Vector3d;
import org.joml.Vector3dc;

public interface Pose3dc {
    Vector3dc position();

    Vector3d transformPosition(Vector3d vec);

    Vector3d transformPositionInverse(Vector3d vec);
}
