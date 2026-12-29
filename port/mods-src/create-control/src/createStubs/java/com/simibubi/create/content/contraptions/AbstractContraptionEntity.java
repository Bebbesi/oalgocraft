package com.simibubi.create.content.contraptions;

import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.level.Level;

public abstract class AbstractContraptionEntity extends Entity {
    protected AbstractContraptionEntity(EntityType<?> type, Level level) {
        super(type, level);
    }

    public Contraption getContraption() {
        throw new AssertionError("stub");
    }
}
