package dev.ryanhcode.sable.sublevel;

import dev.ryanhcode.sable.api.physics.PhysicsPipelineBody;
import net.minecraft.nbt.CompoundTag;

public class ServerSubLevel extends SubLevel implements PhysicsPipelineBody {
    public CompoundTag getUserDataTag() {
        throw new UnsupportedOperationException("stub");
    }

    public void setUserDataTag(CompoundTag tag) {
        throw new UnsupportedOperationException("stub");
    }
}
