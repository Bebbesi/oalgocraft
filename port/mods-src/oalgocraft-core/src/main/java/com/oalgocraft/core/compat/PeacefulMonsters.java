package com.oalgocraft.core.compat;

import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.util.Optional;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.monster.Ghast;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.monster.Phantom;
import net.minecraft.world.entity.monster.cubemob.Slime;

/**
 * The rule for Peaceful difficulty from before Minecraft moved it to the entity type: monsters vanish unless their
 * class says otherwise in {@code shouldDespawnInPeaceful}.
 */
public final class PeacefulMonsters {
    private static final ClassValue<Optional<MethodHandle>> OVERRIDE = new ClassValue<>() {
        @Override
        protected Optional<MethodHandle> computeValue(Class<?> type) {
            for (Class<?> c = type; c != null && c != Mob.class; c = c.getSuperclass()) {
                try {
                    var method = c.getDeclaredMethod("shouldDespawnInPeaceful");
                    method.setAccessible(true);
                    return Optional.of(MethodHandles.lookup()
                            .unreflect(method)
                            .asType(MethodType.methodType(boolean.class, Mob.class)));
                } catch (ReflectiveOperationException | LinkageError | RuntimeException ignored) {
                    // Not declared here: keep looking further up.
                }
            }
            return Optional.empty();
        }
    };

    private PeacefulMonsters() {}

    public static boolean mustVanish(Mob mob) {
        Optional<MethodHandle> override = OVERRIDE.get(mob.getClass());
        if (override.isPresent()) {
            try {
                return (boolean) override.get().invokeExact(mob);
            } catch (Throwable t) {
                throw new IllegalStateException("shouldDespawnInPeaceful of " + mob.getClass().getName(), t);
            }
        }
        return mob instanceof Monster || mob instanceof Slime || mob instanceof Ghast || mob instanceof Phantom;
    }
}
