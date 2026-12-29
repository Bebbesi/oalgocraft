package com.oalgocraft.core.contraption;

import net.minecraft.nbt.CompoundTag;
import org.joml.Quaterniond;
import org.joml.Quaterniondc;
import org.joml.Vector3d;
import org.joml.Vector3dc;

/**
 * Where a contraption last stood still. It is kept in the contraption's own saved data. Connected contraptions are
 * recorded together and share the same {@code stamp}. {@code flung} is set when it was thrown away at a speed that
 * only a physics glitch reaches, and stays until somebody gets it back.
 */
record RestPoint(Vector3d position, Quaterniond turn, String dimension, long stamp, boolean flung) {
    private static final String KEY = "oalgocraft_rest";

    static RestPoint at(Vector3dc position, Quaterniondc turn, String dimension, long stamp) {
        return new RestPoint(new Vector3d(position), new Quaterniond(turn), dimension, stamp, false);
    }

    RestPoint withFlung(boolean value) {
        return new RestPoint(position, turn, dimension, stamp, value);
    }

    static RestPoint read(CompoundTag data) {
        if (data == null) {
            return null;
        }
        CompoundTag tag = data.getCompound(KEY).orElse(null);
        if (tag == null) {
            return null;
        }
        Vector3d position = new Vector3d(tag.getDoubleOr("x", 0), tag.getDoubleOr("y", 0), tag.getDoubleOr("z", 0));
        Quaterniond turn = new Quaterniond(tag.getDoubleOr("qx", 0), tag.getDoubleOr("qy", 0),
                tag.getDoubleOr("qz", 0), tag.getDoubleOr("qw", 1));
        if (!position.isFinite() || !turn.isFinite() || turn.lengthSquared() < 1.0e-6) {
            return null;
        }
        return new RestPoint(position, turn.normalize(), tag.getStringOr("dimension", ""),
                tag.getLongOr("stamp", 0), tag.getBooleanOr("flung", false));
    }

    /** Returns a copy of the contraption's data with this rest point in it. */
    CompoundTag writeTo(CompoundTag data) {
        CompoundTag tag = new CompoundTag();
        tag.putDouble("x", position.x);
        tag.putDouble("y", position.y);
        tag.putDouble("z", position.z);
        tag.putDouble("qx", turn.x);
        tag.putDouble("qy", turn.y);
        tag.putDouble("qz", turn.z);
        tag.putDouble("qw", turn.w);
        tag.putString("dimension", dimension);
        tag.putLong("stamp", stamp);
        tag.putBoolean("flung", flung);
        CompoundTag copy = data == null ? new CompoundTag() : data.copy();
        copy.put(KEY, tag);
        return copy;
    }
}
