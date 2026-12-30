package com.simibubi.create.content.processing.burner;

import net.minecraft.util.StringRepresentable;
import net.minecraft.world.level.block.state.properties.EnumProperty;

public class BlazeBurnerBlock {
    public static final EnumProperty<HeatLevel> HEAT_LEVEL = null;

    public enum HeatLevel implements StringRepresentable {
        NONE,
        SMOULDERING,
        FADING,
        KINDLED,
        SEETHING;

        @Override
        public String getSerializedName() {
            throw new UnsupportedOperationException("stub");
        }
    }
}
