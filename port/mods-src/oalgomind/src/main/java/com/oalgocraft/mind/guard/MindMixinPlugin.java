package com.oalgocraft.mind.guard;

import java.util.List;
import java.util.Locale;
import java.util.Set;
import org.objectweb.asm.tree.ClassNode;
import org.spongepowered.asm.mixin.extensibility.IMixinConfigPlugin;
import org.spongepowered.asm.mixin.extensibility.IMixinInfo;

/**
 * Gates OalgoMind Crash Shield mixins behind {@code -Doalgomind.crashShield=true} (default: disabled; opt-in for QA sessions).
 * Setting {@code -Doalgomind.crashShield=true} enables all crash-shield mixin transformations.
 */
public final class MindMixinPlugin implements IMixinConfigPlugin {
    public static final String SYS_PROP_ENABLED = "oalgomind.crashShield";
    private static final String MIXIN_PACKAGE_PREFIX = "com.oalgocraft.mind.guard.mixin.";

    private boolean crashShieldEnabled = false;

    @Override
    public void onLoad(String mixinPackage) {
        crashShieldEnabled = isCrashShieldEnabled();
    }

    public static boolean isCrashShieldEnabled() {
        String raw = System.getProperty(SYS_PROP_ENABLED);
        return parseEnabledFlag(raw, false);
    }

    public static boolean parseEnabledFlag(String raw, boolean defaultValue) {
        if (raw == null || raw.isBlank()) {
            return defaultValue;
        }
        String normalized = raw.trim().toLowerCase(Locale.ROOT);
        if ("false".equals(normalized) || "0".equals(normalized) || "no".equals(normalized) || "off".equals(normalized)) {
            return false;
        }
        if ("true".equals(normalized) || "1".equals(normalized) || "yes".equals(normalized) || "on".equals(normalized)) {
            return true;
        }
        return defaultValue;
    }

    static boolean shouldApply(String mixinClassName, boolean enabled) {
        if (!enabled || mixinClassName == null) {
            return false;
        }
        return mixinClassName.startsWith(MIXIN_PACKAGE_PREFIX);
    }

    @Override
    public String getRefMapperConfig() {
        return null;
    }

    @Override
    public boolean shouldApplyMixin(String targetClassName, String mixinClassName) {
        return shouldApply(mixinClassName, crashShieldEnabled);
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
