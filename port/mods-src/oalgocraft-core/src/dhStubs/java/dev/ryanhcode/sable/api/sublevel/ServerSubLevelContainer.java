package dev.ryanhcode.sable.api.sublevel;

import dev.ryanhcode.sable.sublevel.ServerSubLevel;
import dev.ryanhcode.sable.sublevel.system.SubLevelPhysicsSystem;
import java.util.List;

public class ServerSubLevelContainer extends SubLevelContainer {
    public List<ServerSubLevel> getAllSubLevels() {
        throw new UnsupportedOperationException("stub");
    }

    public SubLevelPhysicsSystem physicsSystem() {
        throw new UnsupportedOperationException("stub");
    }
}
