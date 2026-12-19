package com.oalgocraft.playtest;

import java.util.List;
import java.util.Set;
import org.objectweb.asm.tree.ClassNode;
import org.spongepowered.asm.mixin.extensibility.IMixinConfigPlugin;
import org.spongepowered.asm.mixin.extensibility.IMixinInfo;

/**
 * Gates every mixin in this test-only mod behind JVM system properties so disabled runs pay
 * zero mixin transformation overhead.
 */
public final class PlaytestMixinPlugin implements IMixinConfigPlugin {
    @Override
    public void onLoad(String mixinPackage) {
    }

    @Override
    public String getRefMapperConfig() {
        return null;
    }

    @Override
    public boolean shouldApplyMixin(String targetClassName, String mixinClassName) {
        return shouldApply(mixinClassName, PlaytestConfig.PLAYTEST_ENABLED, PlaytestConfig.PROFILE_STARTUP_ENABLED);
    }

    static boolean shouldApply(String mixinClassName, boolean playtestEnabled, boolean profileStartupEnabled) {
        if (mixinClassName == null) {
            return false;
        }
        if (mixinClassName.contains(".mixin.profiler.")) {
            return profileStartupEnabled;
        }
        if (mixinClassName.contains(".mixin.guard.")) {
            return playtestEnabled;
        }
        return false;
    }

    @Override
    public void acceptTargets(Set<String> myTargets, Set<String> otherTargets) {
    }

    @Override
    public List<String> getMixins() {
        return null;
    }

    @Override
    public void preApply(String targetClassName, ClassNode targetClass, String mixinClassName, IMixinInfo mixinInfo) {
    }

    @Override
    public void postApply(String targetClassName, ClassNode targetClass, String mixinClassName, IMixinInfo mixinInfo) {
    }
}
