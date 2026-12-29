package dev.ryanhcode.sable;

import dev.ryanhcode.sable.companion.math.BoundingBox3dc;
import dev.ryanhcode.sable.sublevel.ClientSubLevel;
import dev.ryanhcode.sable.sublevel.SubLevel;
import net.minecraft.core.Position;
import net.minecraft.world.level.Level;
import org.joml.Vector3dc;

public class ActiveSableCompanion {
    public Iterable<SubLevel> getAllIntersecting(Level level, BoundingBox3dc box) {
        throw new UnsupportedOperationException("stub");
    }

    public SubLevel getContaining(Level level, Position pos) {
        throw new UnsupportedOperationException("stub");
    }

    public SubLevel getContaining(Level level, Vector3dc pos) {
        throw new UnsupportedOperationException("stub");
    }

    /** The coordinates are chunk coordinates. */
    public SubLevel getContaining(Level level, int chunkX, int chunkZ) {
        throw new UnsupportedOperationException("stub");
    }

    public ClientSubLevel getContainingClient(Position pos) {
        throw new UnsupportedOperationException("stub");
    }

    public ClientSubLevel getContainingClient(double x, double z) {
        throw new UnsupportedOperationException("stub");
    }
}
