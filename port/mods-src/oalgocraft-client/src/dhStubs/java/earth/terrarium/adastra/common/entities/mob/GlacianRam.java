package earth.terrarium.adastra.common.entities.mob;

import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.animal.Animal;
import net.minecraft.world.level.Level;

/** Compile-only stub of a class in Ad Astra. */
public abstract class GlacianRam extends Animal {
    protected GlacianRam(EntityType<? extends Animal> type, Level level) {
        super(type, level);
    }

    public boolean isSheared() {
        throw new UnsupportedOperationException();
    }

    public float getNeckAngle(float partialTick) {
        throw new UnsupportedOperationException();
    }

    public float getHeadAngle(float partialTick) {
        throw new UnsupportedOperationException();
    }
}
