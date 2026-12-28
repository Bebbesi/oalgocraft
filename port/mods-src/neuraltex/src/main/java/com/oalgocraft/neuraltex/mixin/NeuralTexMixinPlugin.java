package com.oalgocraft.neuraltex.mixin;

import org.objectweb.asm.tree.ClassNode;
import org.spongepowered.asm.mixin.extensibility.IMixinConfigPlugin;
import org.spongepowered.asm.mixin.extensibility.IMixinInfo;

import java.util.List;
import java.util.Set;

/**
 * Guards optional Iris PBR integration mixin so the mod loads cleanly both with and without Iris.
 */
public final class NeuralTexMixinPlugin implements IMixinConfigPlugin {
    private boolean irisPresent;

    @Override
    public void onLoad(String mixinPackage) {
        this.irisPresent = NeuralTexMixinPlugin.class.getClassLoader()
                .getResource("net/irisshaders/iris/pbr/loader/AtlasPBRLoader.class") != null;
    }

    @Override
    public String getRefMapperConfig() {
        return null;
    }

    @Override
    public boolean shouldApplyMixin(String targetClassName, String mixinClassName) {
        if (mixinClassName.endsWith("IrisAtlasPbrLoaderMixin")) {
            return irisPresent;
        }
        return true;
    }

    @Override
    public void acceptTargets(Set<String> myTargets, Set<String> otherTargets) {}

    @Override
    public List<String> getMixins() {
        return null;
    }

    @Override
    public void preApply(String targetClassName, ClassNode targetClass, String mixinClassName, IMixinInfo mixinInfo) {}

    @Override
    public void postApply(String targetClassName, ClassNode targetClass, String mixinClassName, IMixinInfo mixinInfo) {}
}
