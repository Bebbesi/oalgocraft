package com.oalgocraft.core;

import java.io.IOException;
import java.util.Map;
import java.util.Set;
import java.util.function.Predicate;
import org.objectweb.asm.ClassReader;
import org.spongepowered.asm.mixin.extensibility.IMixinConfigPlugin;
import org.spongepowered.asm.service.MixinService;

/**
 * Gates optional {@code @Pseudo} compatibility mixins whose target classes are absent in the current
 * mod roster so SpongePowered Mixin skips them before resolving {@code ClassInfo} (avoiding spurious
 * {@code ClassNotFoundException} warnings at startup while automatically re-enabling them if the
 * target mod/class is installed).
 */
public final class OalgoMixinPlugin implements IMixinConfigPlugin {
    private static final int CLASS_EXISTS_FLAGS =
            ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES;

    static final Set<String> OPTIONAL_MIXINS = Set.of(
            "com.oalgocraft.core.mixin.BeeReloadListenerMixin",
            "com.oalgocraft.core.mixin.MoonlightFakeServerLevelMixin",
            "com.oalgocraft.core.mixin.PaviseBlockEntityMixin",
            "com.oalgocraft.core.mixin.PropulsionRcsThrusterUnloadMixin",
            "com.oalgocraft.core.mixin.TfmgEngineBlockStatesMixin",
            "com.oalgocraft.core.mixin.SpringlingEggBlockMixin",
            "com.oalgocraft.core.mixin.client.UndergardenInfusingRecipeTypeMixin",
            "com.oalgocraft.core.mixin.client.VoiceSpellsClientEventsMixin",
            "com.oalgocraft.core.mixin.client.VoiceSpellsControllerMixin"
    );

    /** Classes of a second mod that an optional mixin also needs, besides its target. */
    static final Map<String, String> REQUIRED_CLASSES = Map.of(
            "com.oalgocraft.core.mixin.MoonlightFakeServerLevelMixin",
            "org.valkyrienskies.mod.mixinducks.world.level.NoVSLevelDuck"
    );

    @Override
    public boolean shouldApplyMixin(String targetClassName, String mixinClassName) {
        return shouldApplyMixin(targetClassName, mixinClassName, OalgoMixinPlugin::classExists);
    }

    static boolean shouldApplyMixin(
            String targetClassName,
            String mixinClassName,
            Predicate<String> classExists) {
        if (!OPTIONAL_MIXINS.contains(mixinClassName)) {
            return true;
        }
        String required = REQUIRED_CLASSES.get(mixinClassName);
        return targetClassName != null
                && classExists.test(targetClassName)
                && (required == null || classExists.test(required));
    }

    private static boolean classExists(String className) {
        try {
            return MixinService.getService()
                    .getBytecodeProvider()
                    .getClassNode(className, true, CLASS_EXISTS_FLAGS) != null;
        } catch (ClassNotFoundException | IOException ignored) {
            return false;
        }
    }
}
