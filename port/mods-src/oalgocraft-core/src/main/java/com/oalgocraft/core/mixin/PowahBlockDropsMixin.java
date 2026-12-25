package com.oalgocraft.core.mixin;

import net.minecraft.world.level.block.state.BlockBehaviour;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Redirect;

/**
 * Lets the Energizing Rods, Ender Gates and Player Transmitters of Powah drop when they are broken.
 *
 * <p>Powah registers these three blocks as "no loot table", so breaking them deleted them. Without that mark they use
 * their normal loot table, which this mod ships in {@code data/powah/loot_table}.
 */
@Pseudo
@Mixin(targets = "owmii.powah.block.Blcks", remap = false)
public abstract class PowahBlockDropsMixin {
    @Redirect(
            method = "*",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/world/level/block/state/BlockBehaviour$Properties;noLootTable()Lnet/minecraft/world/level/block/state/BlockBehaviour$Properties;"),
            require = 0)
    private static BlockBehaviour.Properties oalgocraft$keepLootTable(BlockBehaviour.Properties properties) {
        return properties;
    }
}
