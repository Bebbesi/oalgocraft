package dev.ryanhcode.sable.sublevel;

import dev.ryanhcode.sable.api.physics.PhysicsPipelineBody;
import net.minecraft.server.level.ServerLevel;

public class ServerSubLevel extends SubLevel implements PhysicsPipelineBody {
    public ServerLevel getLevel() {
        throw new AssertionError("stub");
    }
}
