package com.latexcraft.v3.blocks.decor;

import net.minecraft.sounds.SoundEvents;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockSetType;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Heavy Steel-Rubber Containment Bulkhead Door ({@code latexcraft:v3_decor_bulkhead_door}) with
 * non-occluding sculpted viewport geometry, vulcanized rubber seals, and hand + redstone
 * actuation.
 */
public final class BulkheadDoorV3Block extends DoorBlock {

    /** Reinforced rubber-steel bulkhead door acoustic &amp; actuation set. */
    public static final BlockSetType BULKHEAD_BLOCK_SET = new BlockSetType(
            true,
            false,
            false,
            BlockSetType.PressurePlateSensitivity.MOBS,
            BlockSoundSets.NETHERITE_BLOCK,
            SoundEvents.IRON_DOOR_CLOSE,
            SoundEvents.IRON_DOOR_OPEN,
            SoundEvents.IRON_TRAPDOOR_CLOSE,
            SoundEvents.IRON_TRAPDOOR_OPEN,
            SoundEvents.METAL_PRESSURE_PLATE_CLICK_OFF,
            SoundEvents.METAL_PRESSURE_PLATE_CLICK_ON,
            SoundEvents.STONE_BUTTON_CLICK_OFF,
            SoundEvents.STONE_BUTTON_CLICK_ON
    );

    public BulkheadDoorV3Block(Properties properties) {
        super(BULKHEAD_BLOCK_SET, properties);
    }

    @Override
    protected VoxelShape getOcclusionShape(BlockState state) {
        return Shapes.empty();
    }

    @Override
    protected boolean useShapeForLightOcclusion(BlockState state) {
        return false;
    }
}
