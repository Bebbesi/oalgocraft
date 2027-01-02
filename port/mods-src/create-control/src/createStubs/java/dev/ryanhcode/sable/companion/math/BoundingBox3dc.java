package dev.ryanhcode.sable.companion.math;

import net.minecraft.world.phys.AABB;

public interface BoundingBox3dc {
    double minX();

    double minY();

    double minZ();

    double maxX();

    double maxY();

    double maxZ();

    AABB toMojang();
}
