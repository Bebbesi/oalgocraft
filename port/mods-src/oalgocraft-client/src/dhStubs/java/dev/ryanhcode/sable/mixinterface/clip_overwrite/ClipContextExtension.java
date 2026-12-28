package dev.ryanhcode.sable.mixinterface.clip_overwrite;

import dev.ryanhcode.sable.sublevel.SubLevel;
import java.util.function.Predicate;

public interface ClipContextExtension {
    SubLevel sable$getIgnoredSubLevel();

    Predicate<SubLevel> sable$getSubLevelIgnoring();

    boolean sable$isIgnoreMainLevel();

    boolean sable$doNotProject();
}
