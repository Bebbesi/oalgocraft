package com.latexcraft.client.fbx.mixin;

import java.util.List;
import java.util.Set;
import net.neoforged.fml.loading.LoadingModList;
import org.objectweb.asm.tree.ClassNode;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.spongepowered.asm.mixin.extensibility.IMixinConfigPlugin;
import org.spongepowered.asm.mixin.extensibility.IMixinInfo;
import org.spongepowered.asm.service.MixinService;

/**
 * Optional mixin gate ensuring {@code FbxSkinRendererMixin} is applied ONLY when
 * {@code fbxskins} is installed on NeoForge 26.4.
 *
 * <p>Contains ZERO {@code dev.fbxskins.*} or {@code net.minecraft.client.*} references.
 */
public final class LatexCraftMixinPlugin implements IMixinConfigPlugin {
    private static final Logger LOGGER = LoggerFactory.getLogger("latexcraft");
    private static volatile boolean logged;

    @Override
    public void onLoad(String mixinPackage) {}

    @Override
    public String getRefMapperConfig() {
        return null;
    }

    @Override
    public boolean shouldApplyMixin(String targetClassName, String mixinClassName) {
        if (!"com.latexcraft.client.fbx.mixin.FbxSkinRendererMixin".equals(mixinClassName)) {
            return true;
        }
        boolean apply = false;
        try {
            LoadingModList mods = LoadingModList.get();
            if (mods != null && mods.getModFileById("fbxskins") != null) {
                apply = true;
            }
        } catch (Throwable ignored) {
        }
        if (!apply) {
            try {
                apply = MixinService.getService()
                        .getBytecodeProvider()
                        .getClassNode("dev.fbxskins.client.SkinRenderer") != null;
            } catch (Throwable ignored) {
                apply = false;
            }
        }
        if (!logged) {
            logged = true;
            LOGGER.info("[LatexCraft] FbxSkinRendererMixin shouldApply={}", apply);
        }
        return apply;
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
