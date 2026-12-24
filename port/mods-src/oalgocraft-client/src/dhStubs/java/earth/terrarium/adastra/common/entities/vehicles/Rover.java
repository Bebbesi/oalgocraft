package earth.terrarium.adastra.common.entities.vehicles;

import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.level.Level;

/** Compile-only stub of a class in Ad Astra. */
public abstract class Rover extends Entity {
    public float wheelXRot;

    protected Rover(EntityType<?> type, Level level) {
        super(type, level);
    }

    public float speed() {
        throw new UnsupportedOperationException();
    }

    public float angle() {
        throw new UnsupportedOperationException();
    }
}
