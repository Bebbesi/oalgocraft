package com.oalgocraft.core;

import java.io.IOException;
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
            "com.oalgocraft.core.mixin.Ae2CraftingTermSlotMixin",
            "com.oalgocraft.core.mixin.SourceFluidMixin",
            "com.oalgocraft.core.mixin.TitaniumFluidMixin",
            "com.oalgocraft.core.mixin.CopycatsMigrationManagerMixin",
            "com.oalgocraft.core.mixin.DhSeedCacheGuardMixin",
            "com.oalgocraft.core.mixin.EssenceVesselColorsMixin",
            "com.oalgocraft.core.mixin.ExplorersCompassListMixin",
            "com.oalgocraft.core.mixin.ExplorersCompassSearchMixin",
            "com.oalgocraft.core.mixin.ImmersiveVehiclesEarlyDamageMixin",
            "com.oalgocraft.core.mixin.InfinityAxeMixin",
            "com.oalgocraft.core.mixin.PaviseBlockEntityMixin",
            "com.oalgocraft.core.mixin.PowahBlockDropsMixin",
            "com.oalgocraft.core.mixin.PropulsionRcsThrusterUnloadMixin",
            "com.oalgocraft.core.mixin.ReservoirScanMixin",
            "com.oalgocraft.core.mixin.SfmTestBarrelTankBlockMixin",
            "com.oalgocraft.core.mixin.SimulatedBurnTimeMixin",
            "com.oalgocraft.core.mixin.SupplementariesSearchLimitMixin",
            "com.oalgocraft.core.mixin.TfmgEngineBlockStatesMixin",
            "com.oalgocraft.core.mixin.SpringlingEggBlockMixin",
            "com.oalgocraft.core.mixin.AdAstraLunarianMixin",
            "com.oalgocraft.core.mixin.AdAstraOffersMixin",
            "com.oalgocraft.core.mixin.AdAstraPlanetAgeMixin",
            "com.oalgocraft.core.mixin.AdAstraEnergizerMixin",
            "com.oalgocraft.core.mixin.AdAstraTraderTimerMixin",
            "com.oalgocraft.core.mixin.FastBenchUtilConflictMixin",
            "com.oalgocraft.core.mixin.GraveStoneBlockMixin",
            "com.oalgocraft.core.mixin.GraveStoneDeathEventsMixin",
            "com.oalgocraft.core.mixin.LegacyUseMixin",
            "com.oalgocraft.core.mixin.ProductiveBeesHiveMixin",
            "com.oalgocraft.core.mixin.TitaniumInventoryMixin",
            "com.oalgocraft.core.mixin.TitaniumPullMixin",
            "com.oalgocraft.core.mixin.TitaniumSidedInsertMixin",
            "com.oalgocraft.core.mixin.TitaniumSlotMixin",
            "com.oalgocraft.core.mixin.client.FtbFaceIconRendererMixin",
            "com.oalgocraft.core.mixin.client.GarnishedJeiCategoriesMixin",
            "com.oalgocraft.core.mixin.client.GravestonePlayerSkinsMixin",
            "com.oalgocraft.core.mixin.client.GravestoneRendererSkinMixin",
            "com.oalgocraft.core.mixin.client.MariesLibItemEditorJeiMixin",
            "com.oalgocraft.core.mixin.client.UndergardenInfusingRecipeTypeMixin",
            "com.oalgocraft.core.mixin.client.VoiceSpellsClientEventsMixin",
            "com.oalgocraft.core.mixin.client.VoiceSpellsControllerMixin"
    );

    @Override
    public boolean shouldApplyMixin(String targetClassName, String mixinClassName) {
        return shouldApplyMixin(targetClassName, mixinClassName, OalgoMixinPlugin::targetClassExists);
    }

    static boolean shouldApplyMixin(
            String targetClassName,
            String mixinClassName,
            Predicate<String> targetExists) {
        if (!OPTIONAL_MIXINS.contains(mixinClassName)) {
            return true;
        }
        return targetClassName != null && targetExists.test(targetClassName);
    }

    private static boolean targetClassExists(String targetClassName) {
        try {
            // NeoForge 26.4 FMLClassBytecodeProvider throws IllegalArgumentException when runTransformers is false.
            return MixinService.getService()
                    .getBytecodeProvider()
                    .getClassNode(targetClassName, true, CLASS_EXISTS_FLAGS) != null;
        } catch (ClassNotFoundException | IOException ignored) {
            return false;
        }
    }
}
