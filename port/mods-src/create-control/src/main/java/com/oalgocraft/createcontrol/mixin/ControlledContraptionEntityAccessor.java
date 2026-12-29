package com.oalgocraft.createcontrol.mixin;

import com.simibubi.create.content.contraptions.ControlledContraptionEntity;
import net.minecraft.core.BlockPos;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

@Mixin(ControlledContraptionEntity.class)
public interface ControlledContraptionEntityAccessor {
    @Accessor("controllerPos")
    BlockPos createControl$getControllerPos();
}
