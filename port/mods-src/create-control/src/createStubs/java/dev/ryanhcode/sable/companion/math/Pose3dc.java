package dev.ryanhcode.sable.companion.math;

import net.minecraft.world.phys.Vec3;
import org.joml.Quaterniondc;
import org.joml.Vector3dc;

public interface Pose3dc {
    Vector3dc position();

    Quaterniondc orientation();

    Vec3 transformPosition(Vec3 local);

    Vec3 transformPositionInverse(Vec3 global);
}
