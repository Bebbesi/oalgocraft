package com.oalgocraft.client.mixin;

import java.io.IOException;
import java.util.List;
import java.util.Set;
import java.util.function.Predicate;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.tree.ClassNode;
import org.spongepowered.asm.mixin.extensibility.IMixinConfigPlugin;
import org.spongepowered.asm.mixin.extensibility.IMixinInfo;
import org.spongepowered.asm.service.IClassBytecodeProvider;
import org.spongepowered.asm.service.IMixinService;
import org.spongepowered.asm.service.MixinService;

/**
 * Guards optional mod-integration mixins (e.g. Distant Horizons, Veil, Sable, CPM) so they only
 * apply when the target class actually exists on the classpath, without loading target classes.
 *
 * <p>Probes {@link MixinService}'s JPMS-aware bytecode provider first so targets living in other
 * named NeoForge 26.4 modules are never skipped when {@code ClassLoader.getResource} returns
 * {@code null}, with a classloader resource fallback for unit-test environments without a booted
 * Mixin service.
 */
public final class OalgoClientMixinPlugin implements IMixinConfigPlugin {
    private static final int CLASS_EXISTS_FLAGS =
            ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES;
    private static final String DH_NEAR_RING_MIXIN = "com.oalgocraft.client.mixin.DhNearRingPriorityMixin";
    private static final String DH_DYNAMIC_NEAR_CLIP_MIXIN = "com.oalgocraft.client.mixin.DhDynamicLoadedRadiusMixin";
    private static final String DH_NETWORK_PRIORITY_MIXIN = "com.oalgocraft.client.mixin.DhNetworkPriorityMixin";
    private static final String DH_SESSION_CONFIG_MIXIN = "com.oalgocraft.client.mixin.DhSessionConfigMixin";
    private static final String DH_SPRITE_PIXEL_GUARD_MIXIN = "com.oalgocraft.client.mixin.DhSpritePixelGuardMixin";
    private static final String MORECULLING_SPRITE_GUARD_MIXIN =
            "com.oalgocraft.client.mixin.MoreCullingSpriteGuardMixin";
    private static final String MORECULLING_TEXTURE_ATLAS_SPRITE_GUARD_MIXIN =
            "com.oalgocraft.client.mixin.MoreCullingTextureAtlasSpriteGuardMixin";
    private static final Set<String> LEGACY_KEY_MIXINS = Set.of(
            "com.oalgocraft.client.mixin.LegacyKeyEventMixin",
            "com.oalgocraft.client.mixin.LegacyKeyStateMixin",
            "com.oalgocraft.client.mixin.SfmKeyStateMixin");
    private static final String MALUM_ARMOR_MIXIN = "com.oalgocraft.client.mixin.MalumArmorMixin";
    private static final String LETS_DO_ARMOR_MIXIN = "com.oalgocraft.client.mixin.LetsDoArmorMixin";
    private static final String CHEMICAL_KEY_MIXIN = "com.oalgocraft.client.mixin.ChemicalKeyRendererMixin";
    private static final String LETS_DO_MODEL_MIXIN = "com.oalgocraft.client.mixin.LetsDoArmorModelMixin";
    private static final String MODULAR_GUI_MIXIN = "com.oalgocraft.client.mixin.ModularGuiContainerMixin";
    private static final String REFINED_STORAGE_MIXIN = "com.oalgocraft.client.mixin.RefinedStorageScreenMixin";
    private static final String DRAWER_MIXIN = "com.oalgocraft.client.mixin.DrawerScreenMixin";
    private static final String POLYMORPH_CONFLICT_SUPPRESS_MIXIN =
            "com.oalgocraft.client.mixin.PolymorphConflictSuppressMixin";
    private static final String SEEDGEN_BIOME_MIXIN = "com.oalgocraft.client.mixin.SeedGenBiomeInitMixin";
    private static final Set<String> AD_ASTRA_HUD_MIXINS = Set.of(
            "com.oalgocraft.client.mixin.AdAstraParticlesMixin",
            "com.oalgocraft.client.mixin.AdAstraPlanetsScreenMixin",
            "com.oalgocraft.client.mixin.AdAstraRecipesMixin",
            "com.oalgocraft.client.mixin.AdAstraRocketMixin",
            "com.oalgocraft.client.mixin.AdAstraShiftMixin",
            "com.oalgocraft.client.mixin.AdAstraSuitTankAccessor",
            "com.oalgocraft.client.mixin.AdAstraTooltipsMixin");
    private static final String SEEDGEN_GPU_FALLBACK_MIXIN = "com.oalgocraft.client.mixin.SeedGenGpuFallbackGuardMixin";
    private static final String JEI_ASYNC_THROTTLE_MIXIN = "com.oalgocraft.client.mixin.JeiAsyncStartThrottleMixin";
    private static final String JEI_PLUGIN_PACE_MIXIN = "com.oalgocraft.client.mixin.JeiPluginCallerPaceMixin";
    private static final String JEI_ANVIL_ABORT_MIXIN = "com.oalgocraft.client.mixin.JeiAnvilRecipeAbortMixin";
    private static final String JEI_STATIONS_MIXIN = "com.oalgocraft.client.mixin.JeiCraftingStationsMixin";
    private static final String JEED_EFFECT_FILTER_MIXIN = "com.oalgocraft.client.mixin.JeedEffectFilterMixin";
    private static final String FTB_PINNED_QUESTS_HIDE_MIXIN =
            "com.oalgocraft.client.mixin.FtbPinnedQuestsHideOnScreenMixin";
    private static final String ESSENCE_VESSEL_MIXIN = "com.oalgocraft.client.mixin.EssenceVesselRendererMixin";
    private static final String AD_ASTRA_ENTITIES_MIXIN = "com.oalgocraft.client.mixin.AdAstraEntityRenderersMixin";
    private static final String AD_ASTRA_BLOCKS_MIXIN = "com.oalgocraft.client.mixin.AdAstraBlockRenderersMixin";
    private static final String VOICECHAT_RENDER_MIXIN = "com.oalgocraft.client.mixin.VoiceChatRenderEventsMixin";
    private static final String CPM_VBUFFERS_MIXIN = "com.oalgocraft.client.mixin.CpmVBuffersMixin";
    private static final String VEIL_SHADER_SOURCE_MIXIN = "com.oalgocraft.client.mixin.VeilGpuShaderSourceMixin";
    private static final String POTATO_VEIL_BLOOM_MIXIN = "com.oalgocraft.client.mixin.PotatoVeilBloomMixin";
    private static final String FRONTEND_GPU_SURFACE_MIXIN = "com.oalgocraft.client.mixin.FrontendGpuSurfaceMixin";
    private static final String VULKAN_COMMAND_ENCODER_MIXIN = "com.oalgocraft.client.mixin.VulkanCommandEncoderMixin";
    private static final String VULKAN_VMA_BLOCK_SIZE_MIXIN = "com.oalgocraft.client.mixin.VulkanVmaBlockSizeMixin";
    private static final String NTGL_MUZZLE_FLASH_MIXIN = "com.oalgocraft.client.mixin.NtglMuzzleFlashMixin";
    private static final String CATNIP_GUI_FLUID_MIXIN = "com.oalgocraft.client.mixin.CatnipGuiFluidMixin";
    private static final String CATNIP_NBT_BLOCKPOS_MIXIN = "com.oalgocraft.client.mixin.CatnipNbtBlockPosMixin";
    private static final String SABLE_CLIENT_CLIP_MIXIN = "com.oalgocraft.client.mixin.SableClientLevelClipMixin";
    private static final String SABLE_BLOCK_UPDATES_MIXIN = "com.oalgocraft.client.mixin.SableBlockUpdatesMixin";
    private static final String SABLE_BLOCK_OUTLINE_MIXIN = "com.oalgocraft.client.mixin.SableBlockOutlineMixin";
    private static final String SABLE_CREATE_AABB_OUTLINE_MIXIN =
            "com.oalgocraft.client.mixin.SableCreateAABBOutlineMixin";
    private static final String SABLE_CREATE_BLOCK_CLUSTER_OUTLINE_MIXIN =
            "com.oalgocraft.client.mixin.SableCreateBlockClusterOutlineMixin";
    private static final Set<String> CREATE_GUI_MODEL_MIXINS = Set.of(
            "com.oalgocraft.client.mixin.CatnipAbstractRenderElementMixin",
            "com.oalgocraft.client.mixin.CatnipGuiRenderBuilderMixin",
            "com.oalgocraft.client.mixin.CatnipGuiBlockModelRenderBuilderMixin",
            "com.oalgocraft.client.mixin.CatnipGuiWindingMixin",
            "com.oalgocraft.client.mixin.CreateGuiNormalMixin",
            "com.oalgocraft.client.mixin.CreateJeiAnimatedBatchMixin",
            "com.oalgocraft.client.mixin.CreateJeiFanCategoryMixin",
            "com.oalgocraft.client.mixin.PonderSceneRendererMixin");
    private static final Set<String> SABLE_LIGHTING_MIXINS = Set.of(
            "com.oalgocraft.client.mixin.SableClientSubLevelLightingMixin",
            "com.oalgocraft.client.mixin.SablePlotSectionSnapshotLightingMixin");
    private static final Set<String> TOOLTIP_MIXINS = Set.of(
            "com.oalgocraft.client.mixin.MachineTooltipsMixin",
            "com.oalgocraft.client.mixin.RefinedStorageTooltipsMixin");
    private static final Set<String> CREATE_ENGINEER_MODEL_MIXINS = Set.of(
            "com.oalgocraft.client.mixin.ZombieCreateEngineerModelMixin",
            "com.oalgocraft.client.mixin.VillagerCreateEngineerModelMixin",
            "com.oalgocraft.client.mixin.PillagerEngineerModelMixin");
    private static final Set<String> SODIUM_XENO_SHELL_MIXINS = Set.of(
            "com.oalgocraft.client.mixin.SodiumAbstractBlockRenderContextAccessor",
            "com.oalgocraft.client.mixin.SodiumBlockRendererMixin");
    private static final Set<String> FBX_ARM_MIXINS = Set.of(
            "com.oalgocraft.client.mixin.FbxArmGunStackMixin",
            "com.oalgocraft.client.mixin.FbxArmJegGunMixin",
            "com.oalgocraft.client.mixin.FbxArmJegRepairToolMixin",
            "com.oalgocraft.client.mixin.FbxArmPointBlankMixin");
    private static final String FBX_CARRYON_POSE_MIXIN =
            "com.oalgocraft.client.mixin.FbxCarryOnThirdPersonPoseMixin";
    private static final String CARRYON_LAYER_POSE_GUARD_MIXIN =
            "com.oalgocraft.client.mixin.CarryOnLayerPoseGuardMixin";
    private static final Set<String> MTS_RIDER_POSE_MIXINS = Set.of(
            "com.oalgocraft.client.mixin.MtsRiderPoseStackPreMixin",
            "com.oalgocraft.client.mixin.MtsRiderPoseStackPostMixin");

    @Override
    public void onLoad(String mixinPackage) {}

    @Override
    public String getRefMapperConfig() {
        return null;
    }

    @Override
    public boolean shouldApplyMixin(String targetClassName, String mixinClassName) {
        return shouldApplyMixin(targetClassName, mixinClassName, OalgoClientMixinPlugin::classExists);
    }

    public static boolean shouldApplyMixin(
            String targetClassName, String mixinClassName, Predicate<String> classProbe) {
        if (SABLE_CLIENT_CLIP_MIXIN.equals(mixinClassName) || SABLE_BLOCK_UPDATES_MIXIN.equals(mixinClassName)) {
            return classProbe.test("dev.ryanhcode.sable.Sable");
        }
        if (SABLE_BLOCK_OUTLINE_MIXIN.equals(mixinClassName)) {
            return classProbe.test("dev.ryanhcode.sable.Sable")
                    && classProbe.test("dev.ryanhcode.sable.mixinterface.PlotBlockRenderStateExtension");
        }
        if (SABLE_CREATE_AABB_OUTLINE_MIXIN.equals(mixinClassName)) {
            return classProbe.test(targetClassName)
                    && classProbe.test(
                            "dev.ryanhcode.sable.neoforge.mixinhelper.compatibility.create.renderers.AABBOutlineRenderingOptions");
        }
        if (SABLE_CREATE_BLOCK_CLUSTER_OUTLINE_MIXIN.equals(mixinClassName)) {
            return classProbe.test(targetClassName)
                    && classProbe.test("dev.ryanhcode.sable.Sable")
                    && classProbe.test("dev.ryanhcode.sable.util.SublevelRenderOffsetHelper");
        }
        if (FBX_CARRYON_POSE_MIXIN.equals(mixinClassName)) {
            return classProbe.test("dev.fbxskins.client.SkinRenderer")
                    && classProbe.test("dev.fbxskins.model.SkinPose$Input")
                    && classProbe.test("tschipp.carryon.client.render.ICarryOnRenderState");
        }
        if (CARRYON_LAYER_POSE_GUARD_MIXIN.equals(mixinClassName)) {
            return classProbe.test("tschipp.carryon.client.render.CarryingItemRenderLayer")
                    && classProbe.test("tschipp.carryon.client.render.CarriedObjectRender");
        }
        if (MTS_RIDER_POSE_MIXINS.contains(mixinClassName)) {
            return classProbe.test("mcinterface261.MtsRiderRenderState");
        }
        if (MORECULLING_TEXTURE_ATLAS_SPRITE_GUARD_MIXIN.equals(mixinClassName)) {
            return classProbe.test("ca.fxco.moreculling.utils.SpriteUtils")
                    && classProbe.test("ca.fxco.moreculling.api.sprite.SpriteOpacity");
        }
        if (DH_NEAR_RING_MIXIN.equals(mixinClassName)
                || DH_DYNAMIC_NEAR_CLIP_MIXIN.equals(mixinClassName)
                || DH_NETWORK_PRIORITY_MIXIN.equals(mixinClassName)
                || DH_SESSION_CONFIG_MIXIN.equals(mixinClassName)
                || DH_SPRITE_PIXEL_GUARD_MIXIN.equals(mixinClassName)
                || MORECULLING_SPRITE_GUARD_MIXIN.equals(mixinClassName)
                || LEGACY_KEY_MIXINS.contains(mixinClassName)
                || MALUM_ARMOR_MIXIN.equals(mixinClassName)
                || LETS_DO_ARMOR_MIXIN.equals(mixinClassName)
                || CHEMICAL_KEY_MIXIN.equals(mixinClassName)
                || LETS_DO_MODEL_MIXIN.equals(mixinClassName)
                || MODULAR_GUI_MIXIN.equals(mixinClassName)
                || REFINED_STORAGE_MIXIN.equals(mixinClassName)
                || DRAWER_MIXIN.equals(mixinClassName)
                || POLYMORPH_CONFLICT_SUPPRESS_MIXIN.equals(mixinClassName)
                || SEEDGEN_BIOME_MIXIN.equals(mixinClassName)
                || AD_ASTRA_HUD_MIXINS.contains(mixinClassName)
                || SEEDGEN_GPU_FALLBACK_MIXIN.equals(mixinClassName)
                || JEI_ASYNC_THROTTLE_MIXIN.equals(mixinClassName)
                || JEI_PLUGIN_PACE_MIXIN.equals(mixinClassName)
                || JEI_ANVIL_ABORT_MIXIN.equals(mixinClassName)
                || JEI_STATIONS_MIXIN.equals(mixinClassName)
                || JEED_EFFECT_FILTER_MIXIN.equals(mixinClassName)
                || FTB_PINNED_QUESTS_HIDE_MIXIN.equals(mixinClassName)
                || ESSENCE_VESSEL_MIXIN.equals(mixinClassName)
                || AD_ASTRA_ENTITIES_MIXIN.equals(mixinClassName)
                || AD_ASTRA_BLOCKS_MIXIN.equals(mixinClassName)
                || VOICECHAT_RENDER_MIXIN.equals(mixinClassName)
                || CPM_VBUFFERS_MIXIN.equals(mixinClassName)
                || VEIL_SHADER_SOURCE_MIXIN.equals(mixinClassName)
                || POTATO_VEIL_BLOOM_MIXIN.equals(mixinClassName)
                || FRONTEND_GPU_SURFACE_MIXIN.equals(mixinClassName)
                || VULKAN_COMMAND_ENCODER_MIXIN.equals(mixinClassName)
                || VULKAN_VMA_BLOCK_SIZE_MIXIN.equals(mixinClassName)
                || NTGL_MUZZLE_FLASH_MIXIN.equals(mixinClassName)
                || CATNIP_GUI_FLUID_MIXIN.equals(mixinClassName)
                || CATNIP_NBT_BLOCKPOS_MIXIN.equals(mixinClassName)
                || CREATE_GUI_MODEL_MIXINS.contains(mixinClassName)
                || SABLE_LIGHTING_MIXINS.contains(mixinClassName)
                || TOOLTIP_MIXINS.contains(mixinClassName)
                || CREATE_ENGINEER_MODEL_MIXINS.contains(mixinClassName)
                || SODIUM_XENO_SHELL_MIXINS.contains(mixinClassName)
                || FBX_ARM_MIXINS.contains(mixinClassName)) {
            return classProbe.test(targetClassName);
        }
        return true;
    }

    public static boolean classExists(String className) {
        return classExists(
                className,
                OalgoClientMixinPlugin::existsViaMixinBytecodeProvider,
                OalgoClientMixinPlugin::existsViaClassLoaderResource);
    }

    public static boolean classExists(
            String className,
            Predicate<String> bytecodeProviderProbe,
            Predicate<String> classLoaderProbe) {
        if (className == null || className.isEmpty()) {
            return false;
        }
        if (bytecodeProviderProbe != null && bytecodeProviderProbe.test(className)) {
            return true;
        }
        return classLoaderProbe != null && classLoaderProbe.test(className);
    }

    private static boolean existsViaMixinBytecodeProvider(String className) {
        try {
            IMixinService service = MixinService.getService();
            if (service == null) {
                return false;
            }
            IClassBytecodeProvider provider = service.getBytecodeProvider();
            // NeoForge 26.4 FMLClassBytecodeProvider.getClassNode rejects runTransformers=false with IllegalArgumentException.
            return provider != null && provider.getClassNode(className, true, CLASS_EXISTS_FLAGS) != null;
        } catch (ClassNotFoundException | IOException | LinkageError | RuntimeException ignored) {
            return false;
        }
    }

    private static boolean existsViaClassLoaderResource(String className) {
        String resource = className.replace('.', '/') + ".class";
        ClassLoader cl = OalgoClientMixinPlugin.class.getClassLoader();
        return cl != null && cl.getResource(resource) != null;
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
