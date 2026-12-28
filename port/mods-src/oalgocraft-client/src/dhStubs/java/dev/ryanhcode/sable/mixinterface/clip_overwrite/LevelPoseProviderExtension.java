package dev.ryanhcode.sable.mixinterface.clip_overwrite;

import dev.ryanhcode.sable.companion.math.Pose3dc;
import dev.ryanhcode.sable.sublevel.SubLevel;

public interface LevelPoseProviderExtension {
    Pose3dc sable$getPose(SubLevel subLevel);
}
