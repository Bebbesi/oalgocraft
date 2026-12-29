package com.oalgocraft.createcontrol.mixin;

import com.simibubi.create.foundation.advancement.AdvancementBehaviour;
import java.util.UUID;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/** Create remembers who placed some machines, for its advancements. That names the owner of machines older than this mod. */
@Mixin(AdvancementBehaviour.class)
public interface AdvancementBehaviourAccessor {
    @Accessor("playerId")
    UUID createControl$getPlayerId();
}
