package com.simibubi.create.content.trains.entity;

import com.simibubi.create.content.contraptions.AbstractContraptionEntity;
import java.util.UUID;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.level.Level;

public abstract class CarriageContraptionEntity extends AbstractContraptionEntity {
    public UUID trainId;

    protected CarriageContraptionEntity(EntityType<?> type, Level level) {
        super(type, level);
    }
}
