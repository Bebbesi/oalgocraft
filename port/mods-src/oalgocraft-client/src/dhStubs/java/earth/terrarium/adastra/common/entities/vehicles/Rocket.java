package earth.terrarium.adastra.common.entities.vehicles;

import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.level.Level;

/** Compile-only stub of a class in Ad Astra. */
public abstract class Rocket extends Entity {
    protected Rocket(EntityType<?> type, Level level) {
        super(type, level);
    }

    public boolean isLaunching() {
        throw new UnsupportedOperationException();
    }

    public boolean hasLaunched() {
        throw new UnsupportedOperationException();
    }
}
