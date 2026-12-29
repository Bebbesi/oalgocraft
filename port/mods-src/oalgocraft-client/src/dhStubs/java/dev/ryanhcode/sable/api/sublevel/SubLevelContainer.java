package dev.ryanhcode.sable.api.sublevel;

import dev.ryanhcode.sable.sublevel.SubLevel;
import java.util.List;
import net.minecraft.world.level.Level;

public abstract class SubLevelContainer {
    public static SubLevelContainer getContainer(Level level) {
        throw new UnsupportedOperationException("stub");
    }

    public List<? extends SubLevel> getAllSubLevels() {
        throw new UnsupportedOperationException("stub");
    }
}
