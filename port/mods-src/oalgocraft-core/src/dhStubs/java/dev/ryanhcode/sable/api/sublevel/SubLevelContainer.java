package dev.ryanhcode.sable.api.sublevel;

import dev.ryanhcode.sable.sublevel.SubLevel;
import java.util.UUID;
import net.minecraft.server.level.ServerLevel;

public abstract class SubLevelContainer {
    public static ServerSubLevelContainer getContainer(ServerLevel level) {
        throw new UnsupportedOperationException("stub");
    }

    public void addObserver(SubLevelObserver observer) {
        throw new UnsupportedOperationException("stub");
    }

    public SubLevel getSubLevel(UUID id) {
        throw new UnsupportedOperationException("stub");
    }
}
