package com.techoptimizer.compat;

import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Objects;
import java.util.function.Predicate;
import net.neoforged.fml.ModList;
import org.jspecify.annotations.Nullable;

/**
 * Runtime rendering, shader, and instancing mod compatibility detector for TechOptimizer.
 * <p>
 * Minecraft 26.4 uses a native Vulkan rendering pipeline; this class never invokes OpenGL
 * and safely detects third-party rendering mods (Sodium, Embeddium, Oculus, Iris, Flywheel,
 * VulkanMod) to expose conservative fallback and adapter bypass flags without conflicts.
 */
public final class RenderingCompatibility {
    public static final String MOD_SODIUM = "sodium";
    public static final String MOD_EMBEDDIUM = "embeddium";
    public static final String MOD_OCULUS = "oculus";
    public static final String MOD_IRIS = "iris";
    public static final String MOD_RADIANTE = "radiante";
    public static final String MOD_FLYWHEEL = "flywheel";
    public static final String MOD_VULKANMOD = "vulkanmod";

    public enum RenderBackend {
        NATIVE_VULKAN("MC 26.4 Native Vulkan"),
        VULKAN_MOD("VulkanMod"),
        SODIUM_COMPAT("Sodium"),
        EMBEDDIUM_COMPAT("Embeddium");

        private final String displayName;

        RenderBackend(String displayName) {
            this.displayName = displayName;
        }

        public String getDisplayName() {
            return displayName;
        }
    }

    private final Predicate<String> modLoadedChecker;

    private volatile boolean sodiumLoaded;
    private volatile boolean embeddiumLoaded;
    private volatile boolean oculusLoaded;
    private volatile boolean irisLoaded;
    private volatile boolean radianteLoaded;
    private volatile boolean flywheelLoaded;
    private volatile boolean vulkanModLoaded;
    private volatile RenderBackend activeBackend = RenderBackend.NATIVE_VULKAN;
    private volatile boolean shaderPackActiveNow;
    private volatile boolean renderingShadowPassNow;

    private static final class IrisApiHandles {
        private static final @Nullable Object INSTANCE;
        private static final @Nullable MethodHandle IS_SHADER_PACK_IN_USE;
        private static final @Nullable MethodHandle IS_RENDERING_SHADOW_PASS;

        static {
            Object inst = null;
            MethodHandle inUse = null;
            MethodHandle shadowPass = null;
            try {
                Class<?> apiClass = Class.forName("net.irisshaders.iris.api.v0.IrisApi");
                MethodHandles.Lookup lookup = MethodHandles.publicLookup();
                MethodHandle getInst = lookup.findStatic(apiClass, "getInstance", MethodType.methodType(apiClass));
                inst = getInst.invoke();
                inUse = lookup.findVirtual(apiClass, "isShaderPackInUse", MethodType.methodType(boolean.class));
                shadowPass = lookup.findVirtual(apiClass, "isRenderingShadowPass", MethodType.methodType(boolean.class));
            } catch (Throwable ignored) {
                inst = null;
                inUse = null;
                shadowPass = null;
            }
            INSTANCE = inst;
            IS_SHADER_PACK_IN_USE = inUse;
            IS_RENDERING_SHADOW_PASS = shadowPass;
        }
    }

    public RenderingCompatibility() {
        this(RenderingCompatibility::isModLoadedSafe);
    }

    /**
     * Package-private / test-friendly constructor accepting a custom mod presence predicate.
     */
    public RenderingCompatibility(Predicate<String> modLoadedChecker) {
        this.modLoadedChecker = Objects.requireNonNull(modLoadedChecker, "modLoadedChecker");
        refresh();
    }

    /**
     * Re-evaluates loaded rendering/shader/instancing mods.
     */
    public synchronized void refresh() {
        this.sodiumLoaded = safeCheck(MOD_SODIUM);
        this.embeddiumLoaded = safeCheck(MOD_EMBEDDIUM);
        this.oculusLoaded = safeCheck(MOD_OCULUS);
        this.irisLoaded = safeCheck(MOD_IRIS);
        this.radianteLoaded = safeCheck(MOD_RADIANTE);
        this.flywheelLoaded = safeCheck(MOD_FLYWHEEL);
        this.vulkanModLoaded = safeCheck(MOD_VULKANMOD);

        if (vulkanModLoaded) {
            this.activeBackend = RenderBackend.VULKAN_MOD;
        } else if (sodiumLoaded) {
            this.activeBackend = RenderBackend.SODIUM_COMPAT;
        } else if (embeddiumLoaded) {
            this.activeBackend = RenderBackend.EMBEDDIUM_COMPAT;
        } else {
            this.activeBackend = RenderBackend.NATIVE_VULKAN;
        }
        refreshShaderFrameState();
    }

    /**
     * Refreshes live Iris shader-pack state via cached {@link MethodHandle}s so shader-OFF
     * sessions skip conservative frustum inflation and {@code AABB} allocations.
     */
    public void refreshShaderFrameState() {
        if (!irisLoaded) {
            shaderPackActiveNow = oculusLoaded || radianteLoaded;
            renderingShadowPassNow = false;
            return;
        }
        Object inst = IrisApiHandles.INSTANCE;
        MethodHandle inUse = IrisApiHandles.IS_SHADER_PACK_IN_USE;
        MethodHandle shadow = IrisApiHandles.IS_RENDERING_SHADOW_PASS;
        if (inst == null || inUse == null) {
            shaderPackActiveNow = true;
            renderingShadowPassNow = false;
            return;
        }
        try {
            boolean active = (boolean) inUse.invoke(inst);
            shaderPackActiveNow = active || oculusLoaded || radianteLoaded;
            renderingShadowPassNow = active && shadow != null && (boolean) shadow.invoke(inst);
        } catch (Throwable ignored) {
            shaderPackActiveNow = true;
            renderingShadowPassNow = false;
        }
    }

    public boolean isShaderPackActiveNow() {
        return shaderPackActiveNow;
    }

    public boolean isRenderingShadowPass() {
        if (!irisLoaded || !shaderPackActiveNow) {
            return false;
        }
        Object inst = IrisApiHandles.INSTANCE;
        MethodHandle shadow = IrisApiHandles.IS_RENDERING_SHADOW_PASS;
        if (inst == null || shadow == null) {
            return renderingShadowPassNow;
        }
        try {
            return (boolean) shadow.invoke(inst);
        } catch (Throwable ignored) {
            return false;
        }
    }

    private boolean safeCheck(String modId) {
        try {
            return modLoadedChecker.test(modId);
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean isModLoadedSafe(String modId) {
        try {
            ModList modList = ModList.get();
            return modList != null && modList.isLoaded(modId);
        } catch (Throwable ignored) {
            return false;
        }
    }

    public boolean isNativeVulkanPipeline() {
        return !vulkanModLoaded;
    }

    public RenderBackend getActiveBackend() {
        return activeBackend;
    }

    public boolean isSodiumLoaded() {
        return sodiumLoaded;
    }

    public boolean isEmbeddiumLoaded() {
        return embeddiumLoaded;
    }

    public boolean isOculusLoaded() {
        return oculusLoaded;
    }

    public boolean isIrisLoaded() {
        return irisLoaded;
    }

    public boolean isRadianteLoaded() {
        return radianteLoaded;
    }

    public boolean isFlywheelLoaded() {
        return flywheelLoaded;
    }

    public boolean isVulkanModLoaded() {
        return vulkanModLoaded;
    }

    public boolean isShaderModActive() {
        return irisLoaded || oculusLoaded || radianteLoaded;
    }

    public boolean isChunkRendererModActive() {
        return sodiumLoaded || embeddiumLoaded || vulkanModLoaded;
    }

    public boolean isInstancingModActive() {
        return flywheelLoaded;
    }

    /**
     * CPU-side voxel-DDA occlusion culling is renderer-agnostic (no GPU queries, no OpenGL),
     * so it remains safe with Sodium/Embeddium/Vulkan. When a shader mod (Iris/Oculus) is active,
     * callers should still allow conservative culling or bypass frustum-only rejection during shadow passes.
     */
    public boolean canUseOcclusionCulling() {
        return true;
    }

    /**
     * When a shader pack is actively in use (or a non-Iris shader mod is loaded), shadow-map
     * passes may submit BlockEntities outside the main camera frustum.
     */
    public boolean shouldUseConservativeFrustumForShaders() {
        return isShaderModActive() && shaderPackActiveNow;
    }

    /**
     * Returns true if animation optimization can safely run for the given BlockEntity/mod.
     * When Flywheel is loaded, Create kinetic visuals may be GPU-instanced via Flywheel;
     * we conservatively bypass per-frame BER animation interception for Flywheel-managed Create kinetics
     * to prevent visual conflicts.
     */
    public boolean shouldBypassAnimationForInstancing(String modId, String blockEntityId) {
        if (!flywheelLoaded) {
            return false;
        }
        if ("create".equals(modId)) {
            return true;
        }
        return blockEntityId != null && blockEntityId.startsWith("flywheel:");
    }

    /**
     * Returns true if BlockEntity extraction interception should be bypassed for compatibility.
     */
    public boolean shouldBypassBlockEntityOptimization(String modId, String blockEntityId) {
        if (flywheelLoaded && "flywheel".equals(modId)) {
            return true;
        }
        return blockEntityId != null && ALWAYS_RENDERED_BLOCK_ENTITIES.contains(blockEntityId);
    }

    /**
     * Block entities whose renderer is the machine's main visual and draws far outside its own
     * block (Draconic Evolution's reactor sun, energy core, fusion crafting and chaos crystal).
     * Culling, LOD suspension or a cached render state would hide or freeze them, so they are
     * always extracted as vanilla would.
     */
    public static final java.util.Set<String> ALWAYS_RENDERED_BLOCK_ENTITIES = java.util.Set.of(
        "draconicevolution:reactor_core",
        "draconicevolution:reactor_stabilizer",
        "draconicevolution:reactor_injector",
        "draconicevolution:storage_core",
        "draconicevolution:core_stabilizer",
        "draconicevolution:energy_pylon",
        "draconicevolution:crafting_core",
        "draconicevolution:crafting_injector",
        "draconicevolution:chaos_crystal",
        "draconicevolution:celestial_manipulator",
        "powah:energizing_orb",
        "powah:energizing_rod"
    );

    public Map<String, Boolean> getDetectedMods() {
        Map<String, Boolean> map = new LinkedHashMap<>();
        map.put(MOD_SODIUM, sodiumLoaded);
        map.put(MOD_EMBEDDIUM, embeddiumLoaded);
        map.put(MOD_OCULUS, oculusLoaded);
        map.put(MOD_IRIS, irisLoaded);
        map.put(MOD_RADIANTE, radianteLoaded);
        map.put(MOD_FLYWHEEL, flywheelLoaded);
        map.put(MOD_VULKANMOD, vulkanModLoaded);
        return Collections.unmodifiableMap(map);
    }

    public String getCompatibilitySummary() {
        StringBuilder sb = new StringBuilder();
        sb.append("Backend=").append(activeBackend.getDisplayName());
        if (sodiumLoaded) sb.append(", Sodium");
        if (embeddiumLoaded) sb.append(", Embeddium");
        if (oculusLoaded) sb.append(", Oculus");
        if (irisLoaded) sb.append(", Iris");
        if (radianteLoaded) sb.append(", Radiante");
        if (flywheelLoaded) sb.append(", Flywheel");
        if (vulkanModLoaded) sb.append(", VulkanMod");
        return sb.toString();
    }
}
