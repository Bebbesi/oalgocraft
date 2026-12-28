package com.oalgocraft.core.safety;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.item.FallingBlockEntity;
import net.minecraft.world.entity.player.Player;
import org.junit.jupiter.api.Test;

class ForeignEntityDataWarnFilterTest {
    @Test
    void downgradesOnlyKnownLegacyForeignEntities() {
        assertTrue(ForeignEntityDataWarnFilter.shouldDowngradeToDebug(LivingEntity.class));
        assertTrue(ForeignEntityDataWarnFilter.shouldDowngradeToDebug(FallingBlockEntity.class));
        assertFalse(ForeignEntityDataWarnFilter.shouldDowngradeToDebug(Player.class));
        assertFalse(ForeignEntityDataWarnFilter.shouldDowngradeToDebug(Entity.class));
        assertFalse(ForeignEntityDataWarnFilter.shouldDowngradeToDebug(null));
    }
}
