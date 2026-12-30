package com.oalgocraft.core.compat;

import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Blocks ported from {@code updateEntityAfterFallOn} react to an entity landing on them. MC 26.4 replaced that
 * method with {@code Block#bounceOn}, but calls it only when the entity bounces, so on an ordinary landing Create's
 * basins, depots, belts, millstones, seats and so on were never told.
 */
public final class LegacyLanding {
    private static final String[] PORTED_PACKAGES = {
            "com.simibubi.create.",
            "com.aesefficio.interiors.",
            "com.cake.trading_floor.",
            "com.mrh0.createaddition.",
            "com.oierbravo.createsifter.",
            "dev.lopyluna.dndesires.",
            "plus.dragons.createenchantmentindustry.",
            "dev.latvian.mods.kubejs."};

    private static final ClassValue<Boolean> REACTS_TO_LANDING = new ClassValue<>() {
        @Override
        protected Boolean computeValue(Class<?> type) {
            return reactsToLanding(type);
        }
    };

    private LegacyLanding() {}

    public static boolean reactsToLanding(Block block) {
        return REACTS_TO_LANDING.get(block.getClass());
    }

    /** True when the block, or a class it extends, got its {@code bounceOn} from {@code updateEntityAfterFallOn}. */
    static boolean reactsToLanding(Class<?> blockClass) {
        for (Class<?> type = blockClass; type != null && type != Block.class; type = type.getSuperclass()) {
            if (isPorted(type.getName()) && declaresBounceOn(type)) {
                return true;
            }
        }
        return false;
    }

    static boolean isPorted(String className) {
        for (int i = 0; i < PORTED_PACKAGES.length; i++) {
            if (className.startsWith(PORTED_PACKAGES[i])) {
                return true;
            }
        }
        return false;
    }

    private static boolean declaresBounceOn(Class<?> type) {
        try {
            type.getDeclaredMethod(
                    "bounceOn", Level.class, BlockState.class, BlockPos.class, Entity.class, double.class);
            return true;
        } catch (NoSuchMethodException | LinkageError e) {
            return false;
        }
    }
}
