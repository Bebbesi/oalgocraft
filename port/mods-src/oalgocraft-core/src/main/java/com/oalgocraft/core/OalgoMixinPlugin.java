package com.oalgocraft.core;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Locale;
import java.util.Set;
import java.util.function.BooleanSupplier;
import java.util.function.Predicate;
import net.neoforged.fml.loading.FMLPaths;
import org.objectweb.asm.ClassReader;
import org.spongepowered.asm.mixin.extensibility.IMixinConfigPlugin;
import org.spongepowered.asm.service.MixinService;

/**
 * Gates optional {@code @Pseudo} compatibility mixins whose target classes are absent in the current
 * mod roster so SpongePowered Mixin skips them before resolving {@code ClassInfo} (avoiding spurious
 * {@code ClassNotFoundException} warnings at startup while automatically re-enabling them if the
 * target mod/class is installed). Also skips {@code UtilIoPoolCapMixin} when Kreno's {@code utilVT}
 * virtual-thread overwrite on {@code Util#makeIoExecutor} is active.
 */
public final class OalgoMixinPlugin implements IMixinConfigPlugin {
    private static final int CLASS_EXISTS_FLAGS =
            ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES;
    static final String UTIL_IO_POOL_CAP_MIXIN = "com.oalgocraft.core.mixin.UtilIoPoolCapMixin";
    static final String KRENO_BOOTSTRAP_CLASS = "one.pkg.kreno.shared.ModMixinBootstrap";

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
            "com.oalgocraft.core.mixin.CuriosMenuConflictMixin",
            "com.oalgocraft.core.mixin.CuttingBoardMenuConflictMixin",
            "com.oalgocraft.core.mixin.IeCraftingTableMenuConflictMixin",
            "com.oalgocraft.core.mixin.PolymorphSelectionConflictMixin",
            "com.oalgocraft.core.mixin.RefinedStorageMenuConflictMixin",
            "com.oalgocraft.core.mixin.RefinedStorageRecipeMatrixConflictMixin",
            "com.oalgocraft.core.mixin.RefinedStorageResultSlotConflictMixin",
            "com.oalgocraft.core.mixin.StorageNetworkConflictMixin",
            "com.oalgocraft.core.mixin.TinkersCraftingStationConflictMixin",
            "com.oalgocraft.core.mixin.TomsStorageConflictMixin",
            "com.oalgocraft.core.mixin.TomsStorageMenuConflictMixin",
            "com.oalgocraft.core.mixin.TomsStorageResultSlotConflictMixin",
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
        return shouldApplyMixin(
                targetClassName,
                mixinClassName,
                OalgoMixinPlugin::targetClassExists,
                OalgoMixinPlugin::isKrenoUtilVtEnabled);
    }

    static boolean shouldApplyMixin(
            String targetClassName,
            String mixinClassName,
            Predicate<String> targetExists) {
        return shouldApplyMixin(
                targetClassName,
                mixinClassName,
                targetExists,
                OalgoMixinPlugin::isKrenoUtilVtEnabled);
    }

    static boolean shouldApplyMixin(
            String targetClassName,
            String mixinClassName,
            Predicate<String> targetExists,
            BooleanSupplier krenoUtilVtEnabled) {
        if (UTIL_IO_POOL_CAP_MIXIN.equals(mixinClassName)) {
            return !(targetExists.test(KRENO_BOOTSTRAP_CLASS) && krenoUtilVtEnabled.getAsBoolean());
        }
        if (!OPTIONAL_MIXINS.contains(mixinClassName)) {
            return true;
        }
        return targetClassName != null && targetExists.test(targetClassName);
    }

    static boolean isKrenoUtilVtEnabled() {
        try {
            Path configPath = resolveKrenoConfigPath();
            if (!Files.isRegularFile(configPath)) {
                return true;
            }
            return parseKrenoUtilVt(Files.readString(configPath, StandardCharsets.UTF_8));
        } catch (IOException | RuntimeException ignored) {
            // Kreno defaults utilVT to true when config/kreno.yaml is absent or unreadable.
            return true;
        }
    }

    static boolean parseKrenoUtilVt(String yaml) {
        if (yaml == null || yaml.isEmpty()) {
            return true;
        }
        boolean inMixinSection = false;
        String[] lines = yaml.split("\\R");
        for (String rawLine : lines) {
            int hash = rawLine.indexOf('#');
            String line = hash >= 0 ? rawLine.substring(0, hash) : rawLine;
            String trimmed = line.trim();
            if (trimmed.isEmpty()) {
                continue;
            }
            boolean indented = !line.isEmpty() && Character.isWhitespace(line.charAt(0));
            if (!indented) {
                inMixinSection = trimmed.equals("mixin:");
                continue;
            }
            if (!inMixinSection || !trimmed.startsWith("utilVT:")) {
                continue;
            }
            String value = trimmed.substring("utilVT:".length()).trim();
            if ((value.startsWith("\"") && value.endsWith("\"") && value.length() >= 2)
                    || (value.startsWith("'") && value.endsWith("'") && value.length() >= 2)) {
                value = value.substring(1, value.length() - 1).trim();
            }
            String lower = value.toLowerCase(Locale.ROOT);
            if ("false".equals(lower)) {
                return false;
            }
            if ("true".equals(lower)) {
                return true;
            }
            return true;
        }
        return true;
    }

    private static Path resolveKrenoConfigPath() {
        try {
            Path configDir = FMLPaths.CONFIGDIR.get();
            if (configDir != null) {
                return configDir.resolve("kreno.yaml");
            }
        } catch (Throwable ignored) {
            // Standalone unit tests without FML bootstrap fall back to relative config/.
        }
        return Path.of("config", "kreno.yaml");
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
