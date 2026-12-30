package com.latexcraft.client.fbx.polish;

import com.latexcraft.ModDataComponents;
import com.latexcraft.config.LatexClientConfig;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.util.Locale;
import net.minecraft.core.component.DataComponents;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.component.DyedItemColor;
import org.jetbrains.annotations.Nullable;

/**
 * Pure per-draw material color &amp; gloss polisher and soft-reflective Iris/Oculus shadow-pass
 * guard for LatexCraft's 3D FBX wearables.
 *
 * <p><strong>Zero shared-buffer mutation:</strong> every tint, gloss specular lift, and per-part
 * color multiplication is computed purely on primitive packed ARGB {@code int} values in CPU
 * registers — shared {@code SkinModel} buffers are NEVER mutated across players.
 *
 * <p><strong>Zero hard classloading:</strong> contains zero direct bytecode references to
 * {@code dev.fbxskins.*}, {@code net.irisshaders.*}, {@code net.coderbot.iris.*}, or
 * {@code net.minecraft.client.*}. Iris/Oculus shadow-pass detection uses one-time cached
 * {@link MethodHandle} soft reflection with zero per-frame allocations.
 */
public final class FbxMaterialPolisher {
    /** Neutral white tint preserving handcrafted dark obsidian latex + chrome textures. */
    public static final int UNTINTED_WHITE = 0xFFFFFFFF;

    /**
     * Full-bright packed lightmap value ({@code 0x00F000F0}, matching
     * {@code LightCoordsUtil.FULL_BRIGHT}) used for active emissive cyan NV optics.
     */
    public static final int FULL_BRIGHT_LIGHT = 0x00F000F0;

    /**
     * Subtle dimmed cyan-slate tint applied to {@code *Emissive*} tactical optic parts when
     * Night Vision is toggled OFF so toggling NV ON produces a crisp luminous jump.
     */
    public static final int EMISSIVE_NV_OFF_TINT = 0xFF708890;

    /**
     * Hardware, sole, visor, and emissive part-name tokens that MUST ALWAYS remain un-tinted
     * ({@code 0xFFFFFFFF}) regardless of wearable dye color.
     */
    private static final String[] PRESERVED_HARDWARE_TOKENS = {
            "metal", "steel", "chrome", "hardware", "buckle", "ring", "zipper",
            "clasp", "shackle", "rivet", "chain", "optic",
            "sole", "visor", "glass", "lens", "emissive"
    };

    /**
     * Dyeable latex/rubber body part-name tokens tinted by {@code LATEX_COLOR} / {@code DYED_COLOR}
     * (only when NOT matched by {@link #PRESERVED_HARDWARE_TOKENS}).
     */
    private static final String[] DYEABLE_BODY_TOKENS = {
            "latex", "rubber", "band", "catsuit", "harness", "collar",
            "gloves", "boots", "heels", "straps", "filter"
    };

    // Cool-white wet rubber specular highlight target RGB
    private static final int SPECULAR_TINT_R = 238;
    private static final int SPECULAR_TINT_G = 244;
    private static final int SPECULAR_TINT_B = 255;

    // Gloss threshold below which latex transitions toward matte vulcanized rubber
    private static final float MATTE_THRESHOLD = 0.35f;
    // Maximum vanilla color-tint specular sheen lift (kept subtle so Blinn-Phong + dark latex pop)
    private static final float MAX_VANILLA_SPECULAR_LIFT = 0.18f;
    // Maximum Iris albedo gloss lift (strictly tiny to preserve LabPBR energy conservation)
    private static final float MAX_IRIS_ALBEDO_LIFT = 0.04f;

    // One-time soft reflection cache for Iris (net.irisshaders.iris) & Oculus (net.coderbot.iris)
    private static volatile boolean probeCompleted;
    private static volatile boolean irisOrOculusDetected;
    private static @Nullable Object irisApiInstance;
    private static @Nullable MethodHandle irisShaderPackInUseHandle;
    private static @Nullable MethodHandle irisApiShadowPassHandle;
    private static @Nullable MethodHandle shadowStateActiveHandle;
    private static @Nullable MethodHandle shadowRendererActiveGetter;

    // Cached once per render frame via refreshFrameState() to avoid redundant per-draw calls
    private static volatile boolean cachedShaderPackInUse;

    // Optional deterministic overrides for unit testing (null in production)
    private static volatile @Nullable Boolean shadowPassTestOverride;
    private static volatile @Nullable Boolean shaderPackTestOverride;

    private FbxMaterialPolisher() {}

    // -------------------------------------------------------------------------
    // ItemStack component extraction
    // -------------------------------------------------------------------------

    /**
     * Extracts the per-draw dye tint ARGB from {@link ModDataComponents#LATEX_COLOR} (falling back
     * to {@link DataComponents#DYED_COLOR}, then {@link #UNTINTED_WHITE}). Default obsidian black
     * resolves to {@link #UNTINTED_WHITE} so dark latex + chrome textures are never double-darkened.
     */
    public static int extractDrawTintArgb(@Nullable ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return UNTINTED_WHITE;
        }
        Integer custom = stack.get(ModDataComponents.LATEX_COLOR.get());
        if (custom != null) {
            return normalizeDrawTintArgb(custom);
        }
        DyedItemColor dyed = stack.get(DataComponents.DYED_COLOR);
        if (dyed != null) {
            return normalizeDrawTintArgb(dyed.rgb());
        }
        return UNTINTED_WHITE;
    }

    /**
     * Extracts the normalized gloss factor in {@code [0.0f, 1.0f]} from
     * {@link ModDataComponents#LATEX_GLOSS}.
     */
    public static float extractGloss(@Nullable ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return ModDataComponents.DEFAULT_LATEX_GLOSS;
        }
        Float gloss = stack.get(ModDataComponents.LATEX_GLOSS.get());
        return gloss != null ? clampGlossValue(gloss) : ModDataComponents.DEFAULT_LATEX_GLOSS;
    }

    // -------------------------------------------------------------------------
    // Pure per-draw color & gloss math (zero allocations, zero shared mutation)
    // -------------------------------------------------------------------------

    /**
     * Normalizes an RGB or ARGB integer to an opaque ARGB value when the alpha byte is zero
     * (pure Java, avoids triggering {@link ModDataComponents} static registry initialization).
     */
    public static int normalizeOpaqueArgb(int rgbOrArgb) {
        return (rgbOrArgb & 0xFF000000) == 0 ? (0xFF000000 | rgbOrArgb) : rgbOrArgb;
    }

    /**
     * Clamps a gloss value into {@code [0.0f, 1.0f]}, substituting
     * {@link ModDataComponents#DEFAULT_LATEX_GLOSS} for non-finite inputs.
     */
    public static float clampGlossValue(float gloss) {
        if (!Float.isFinite(gloss)) {
            return ModDataComponents.DEFAULT_LATEX_GLOSS;
        }
        return Math.max(0.0f, Math.min(1.0f, gloss));
    }

    /**
     * Normalizes a raw RGB/ARGB component value into a per-draw tint multiplier, mapping the
     * canonical default obsidian color to {@link #UNTINTED_WHITE} so base textures keep full detail.
     */
    public static int normalizeDrawTintArgb(int rawColor) {
        int argb = normalizeOpaqueArgb(rawColor);
        return (argb == ModDataComponents.DEFAULT_LATEX_COLOR || argb == UNTINTED_WHITE)
                ? UNTINTED_WHITE
                : argb;
    }

    /**
     * Computes exact per-channel ARGB multiplication {@code (a * b + 127) / 255} without float
     * rounding drift or object allocation.
     */
    public static int multiplyArgb(int firstArgb, int secondArgb) {
        if (firstArgb == UNTINTED_WHITE) {
            return secondArgb;
        }
        if (secondArgb == UNTINTED_WHITE) {
            return firstArgb;
        }
        int a = (((firstArgb >>> 24) & 0xFF) * ((secondArgb >>> 24) & 0xFF) + 127) / 255;
        int r = (((firstArgb >>> 16) & 0xFF) * ((secondArgb >>> 16) & 0xFF) + 127) / 255;
        int g = (((firstArgb >>> 8) & 0xFF) * ((secondArgb >>> 8) & 0xFF) + 127) / 255;
        int b = ((firstArgb & 0xFF) * (secondArgb & 0xFF) + 127) / 255;
        return (a << 24) | (r << 16) | (g << 8) | b;
    }

    /**
     * Computes effective gloss intensity in {@code [0.0f, 2.0f]} from an item's
     * {@code LATEX_GLOSS} and client {@code glossSpecularBoost}. Always returns {@code 0.0f} during
     * an Iris/Oculus shadow pass so specular computation is skipped cleanly.
     */
    public static float computeEffectiveGloss(float itemGloss, float specularBoost, boolean shadowPass) {
        if (shadowPass) {
            return 0.0f;
        }
        float clampedGloss = clampGlossValue(itemGloss);
        float clampedBoost = LatexClientConfig.clampGlossSpecularBoost(specularBoost);
        float product = clampedGloss * clampedBoost;
        return Float.isFinite(product) ? Math.max(0.0f, Math.min(2.0f, product)) : 0.0f;
    }

    /**
     * Applies per-draw gloss specular tint polish to a wearable's ARGB tint color without mutating
     * any shared {@code SkinModel} buffers.
     *
     * <ul>
     *   <li>During shadow passes ({@code shadowPass == true}): returns normalized {@code dyeTintArgb}
     *       immediately, skipping all redundant specular math.</li>
     *   <li>With Iris/Oculus shaders active ({@code shaderPackActive == true}): preserves PBR
     *       albedo energy conservation (LabPBR {@code _s.png} handles specular reflections), applying
     *       at most a tiny matte attenuation or subtle high-boost highlight lift.</li>
     *   <li>In vanilla rendering ({@code shaderPackActive == false}): lifts dyed latex subtly
     *       toward a crisp cool-white rubber specular sheen proportional to
     *       {@code gloss * specularBoost}, while preserving {@link #UNTINTED_WHITE} undyed pieces
     *       at full texture fidelity.</li>
     * </ul>
     */
    public static int computePolishedTintArgb(
            int dyeTintArgb,
            float itemGloss,
            float specularBoost,
            boolean shadowPass,
            boolean shaderPackActive
    ) {
        int normalized = normalizeOpaqueArgb(dyeTintArgb);
        if (shadowPass) {
            return normalized;
        }

        float effectiveGloss = computeEffectiveGloss(itemGloss, specularBoost, false);
        int a = (normalized >>> 24) & 0xFF;
        int r = (normalized >>> 16) & 0xFF;
        int g = (normalized >>> 8) & 0xFF;
        int b = normalized & 0xFF;

        // Matte finish attenuation when gloss is deliberately low (e.g. unpolished rubber)
        if (effectiveGloss < MATTE_THRESHOLD) {
            float matteRatio = (MATTE_THRESHOLD - effectiveGloss) / MATTE_THRESHOLD;
            float scale = 1.0f - (0.10f * matteRatio);
            r = clampChannel(Math.round(r * scale));
            g = clampChannel(Math.round(g * scale));
            b = clampChannel(Math.round(b * scale));
            return (a << 24) | (r << 16) | (g << 8) | b;
        }

        // Neutral white undyed pieces already carry handcrafted obsidian-black + chrome contrast
        if (r == 255 && g == 255 && b == 255) {
            return normalized;
        }

        float lift;
        if (shaderPackActive) {
            // LabPBR handles physical reflections; only nudge albedo slightly above boost > 1.25
            float excess = Math.max(0.0f, effectiveGloss - 1.25f);
            lift = Math.min(MAX_IRIS_ALBEDO_LIFT, excess * 0.053f);
        } else {
            float excess = effectiveGloss - MATTE_THRESHOLD;
            lift = Math.min(MAX_VANILLA_SPECULAR_LIFT, excess * 0.11f);
        }

        if (lift <= 1.0e-4f) {
            return normalized;
        }

        // Blend channels softly upward toward cool wet-latex highlight without washing out dark tones
        int outR = r < SPECULAR_TINT_R ? clampChannel(r + Math.round((SPECULAR_TINT_R - r) * lift)) : r;
        int outG = g < SPECULAR_TINT_G ? clampChannel(g + Math.round((SPECULAR_TINT_G - g) * lift)) : g;
        int outB = b < SPECULAR_TINT_B ? clampChannel(b + Math.round((SPECULAR_TINT_B - b) * lift)) : b;
        return (a << 24) | (outR << 16) | (outG << 8) | outB;
    }

    /**
     * Computes the final per-part draw ARGB color by multiplying {@code partBaseColorArgb} with the
     * polished dye+gloss tint (preserving translucent visor/lens parts untouched so dye never
     * opaques glass).
     */
    public static int computePerPartDrawColor(
            int partBaseColorArgb,
            boolean partTranslucent,
            int dyeTintArgb,
            float itemGloss,
            float specularBoost,
            boolean shadowPass,
            boolean shaderPackActive
    ) {
        if (partTranslucent) {
            return partBaseColorArgb;
        }
        int polishedTint = computePolishedTintArgb(
                dyeTintArgb,
                itemGloss,
                specularBoost,
                shadowPass,
                shaderPackActive
        );
        return multiplyArgb(partBaseColorArgb, polishedTint);
    }

    // -------------------------------------------------------------------------
    // Hardware-preserving selective dyeing & emissive NV optics (pure Java)
    // -------------------------------------------------------------------------

    /**
     * Returns {@code true} iff {@code partName} identifies an emissive optics/LED mesh part (e.g.
     * {@code TactMask_Emissive}).
     */
    public static boolean isEmissivePartName(@Nullable String partName) {
        return partName != null && partName.toLowerCase(Locale.ROOT).contains("emissive");
    }

    /**
     * Returns {@code true} iff {@code partName} identifies metallic hardware, chrome clasps/rings,
     * zippers, commando/crimson stiletto soles, smoked visors/lenses, or emissive optics that MUST
     * NEVER be tinted by wearable dye colors.
     */
    public static boolean isPreservedHardwarePartName(@Nullable String partName) {
        if (partName == null || partName.isBlank()) {
            return false;
        }
        String low = partName.toLowerCase(Locale.ROOT);
        for (int i = 0; i < PRESERVED_HARDWARE_TOKENS.length; i++) {
            if (low.contains(PRESERVED_HARDWARE_TOKENS[i])) {
                return true;
            }
        }
        // Preserve iconic crimson stiletto outsoles (e.g. LatexHeels_Crimson) untinted at any dye color
        return low.endsWith("_crimson") || low.equals("crimson");
    }

    /**
     * Returns {@code true} iff {@code partName} identifies a dyeable latex/rubber body part and
     * is NOT excluded by {@link #isPreservedHardwarePartName(String)}.
     */
    public static boolean isDyeableBodyPartName(@Nullable String partName) {
        if (partName == null || partName.isBlank() || isPreservedHardwarePartName(partName)) {
            return false;
        }
        String low = partName.toLowerCase(Locale.ROOT);
        for (int i = 0; i < DYEABLE_BODY_TOKENS.length; i++) {
            if (low.contains(DYEABLE_BODY_TOKENS[i])) {
                return true;
            }
        }
        return false;
    }

    /**
     * Decides whether a {@code SkinModel.Part} should receive the wearable's dye tint.
     *
     * <ul>
     *   <li>Translucent glass/visor parts ALWAYS return {@code false}.</li>
     *   <li>Hardware/chrome/steel/buckle/ring/zipper/sole/crimson-outsole/visor/lens/emissive parts
     *       ALWAYS return {@code false} (render un-tinted {@code 0xFFFFFFFF}).</li>
     *   <li>Named latex/rubber body parts return {@code true}.</li>
     *   <li>Unnamed opaque parts ({@code null}/blank) default to {@code true} for legacy callers.</li>
     * </ul>
     */
    public static boolean shouldTintPart(@Nullable String partName, boolean partTranslucent) {
        if (partTranslucent) {
            return false;
        }
        if (partName == null || partName.isBlank()) {
            return true;
        }
        return isDyeableBodyPartName(partName);
    }

    /**
     * Resolves the ARGB tint multiplier to apply to a single named part:
     * <ul>
     *   <li>Emissive NV parts return {@link #UNTINTED_WHITE} when {@code emissiveActive} is
     *       {@code true} (preserving bright cyan texture RGB at full luminosity), or
     *       {@link #EMISSIVE_NV_OFF_TINT} when NV is off.</li>
     *   <li>Non-dyeable hardware/sole/visor parts ALWAYS return {@link #UNTINTED_WHITE}.</li>
     *   <li>Dyeable latex/rubber body parts return normalized {@code dyeTintArgb}.</li>
     * </ul>
     */
    public static int resolvePartTintArgb(
            @Nullable String partName,
            boolean partTranslucent,
            int dyeTintArgb,
            boolean emissiveActive
    ) {
        if (isEmissivePartName(partName)) {
            return emissiveActive ? UNTINTED_WHITE : EMISSIVE_NV_OFF_TINT;
        }
        if (!shouldTintPart(partName, partTranslucent)) {
            return UNTINTED_WHITE;
        }
        return normalizeOpaqueArgb(dyeTintArgb);
    }

    /**
     * Resolves the packed lightmap value for a single named part: returns
     * {@link #FULL_BRIGHT_LIGHT} ({@code 0x00F000F0}) when {@code emissiveActive} is {@code true}
     * and {@code partName} is an emissive part; otherwise returns {@code normalPackedLight}.
     */
    public static int resolvePartPackedLight(
            @Nullable String partName,
            boolean emissiveActive,
            int normalPackedLight
    ) {
        return (emissiveActive && isEmissivePartName(partName)) ? FULL_BRIGHT_LIGHT : normalPackedLight;
    }

    /**
     * Hardware-preserving overload of {@link #computePerPartDrawColor} that inspects
     * {@code partName} so chrome/steel/sole/visor/crimson-outsole/emissive parts stay un-tinted
     * while latex/rubber body parts receive the polished dye+gloss tint.
     */
    public static int computePerPartDrawColor(
            @Nullable String partName,
            int partBaseColorArgb,
            boolean partTranslucent,
            int dyeTintArgb,
            float itemGloss,
            float specularBoost,
            boolean shadowPass,
            boolean shaderPackActive,
            boolean emissiveActive
    ) {
        if (isEmissivePartName(partName)) {
            int eTint = emissiveActive ? UNTINTED_WHITE : EMISSIVE_NV_OFF_TINT;
            return multiplyArgb(partBaseColorArgb, eTint);
        }
        if (!shouldTintPart(partName, partTranslucent)) {
            return partBaseColorArgb;
        }
        int polishedTint = computePolishedTintArgb(
                dyeTintArgb,
                itemGloss,
                specularBoost,
                shadowPass,
                shaderPackActive
        );
        return multiplyArgb(partBaseColorArgb, polishedTint);
    }

    /** Convenience overload with {@code emissiveActive = false}. */
    public static int computePerPartDrawColor(
            @Nullable String partName,
            int partBaseColorArgb,
            boolean partTranslucent,
            int dyeTintArgb,
            float itemGloss,
            float specularBoost,
            boolean shadowPass,
            boolean shaderPackActive
    ) {
        return computePerPartDrawColor(
                partName,
                partBaseColorArgb,
                partTranslucent,
                dyeTintArgb,
                itemGloss,
                specularBoost,
                shadowPass,
                shaderPackActive,
                false
        );
    }

    // -------------------------------------------------------------------------
    // Iris / Oculus shadow-pass safety guard (soft reflection, zero GC)
    // -------------------------------------------------------------------------

    /** Refreshes per-frame cached Iris/Oculus shader-pack state (call on {@code RenderFrameEvent.Pre}). */
    public static void refreshFrameState() {
        ensureIrisProbe();
        if (!irisOrOculusDetected || irisApiInstance == null || irisShaderPackInUseHandle == null) {
            cachedShaderPackInUse = false;
            return;
        }
        try {
            cachedShaderPackInUse = (boolean) irisShaderPackInUseHandle.invokeExact(irisApiInstance);
        } catch (Throwable ignored) {
            cachedShaderPackInUse = false;
        }
    }

    /** Returns {@code true} if Iris or Oculus runtime classes were detected on the classpath. */
    public static boolean isIrisOrOculusPresent() {
        ensureIrisProbe();
        return irisOrOculusDetected;
    }

    /** Returns {@code true} if an Iris/Oculus shader pack is currently active. */
    public static boolean isShaderPackInUse() {
        Boolean override = shaderPackTestOverride;
        if (override != null) {
            return override;
        }
        ensureIrisProbe();
        return cachedShaderPackInUse;
    }

    /**
     * Live zero-allocation check for whether Iris or Oculus is currently rendering a shadow pass.
     *
     * <p>Queried live (never cached across a whole frame) because the shadow pass executes inside
     * the same render frame right before the main color pass.
     */
    public static boolean isShadowPassRendering() {
        Boolean override = shadowPassTestOverride;
        if (override != null) {
            return override;
        }
        ensureIrisProbe();
        if (!irisOrOculusDetected) {
            return false;
        }
        if (shadowStateActiveHandle != null) {
            try {
                if ((boolean) shadowStateActiveHandle.invokeExact()) {
                    return true;
                }
            } catch (Throwable ignored) {
            }
        }
        if (irisApiInstance != null && irisApiShadowPassHandle != null) {
            try {
                if ((boolean) irisApiShadowPassHandle.invokeExact(irisApiInstance)) {
                    return true;
                }
            } catch (Throwable ignored) {
            }
        }
        if (shadowRendererActiveGetter != null) {
            try {
                return (boolean) shadowRendererActiveGetter.invokeExact();
            } catch (Throwable ignored) {
            }
        }
        return false;
    }

    /**
     * Returns {@code true} when {@link LatexClientConfig#irisSafeShadowPass()} is enabled and an
     * Iris/Oculus shadow pass is currently active.
     */
    public static boolean shouldSkipShadowPass() {
        return LatexClientConfig.irisSafeShadowPass() && isShadowPassRendering();
    }

    /**
     * Test-only hook allowing standalone JUnit 5 tests to simulate Iris/Oculus shadow-pass and
     * shader-pack states cleanly without needing Iris loaded. Pass {@code null} to restore live
     * soft reflection.
     */
    public static void setOverridesForTesting(@Nullable Boolean shadowPass, @Nullable Boolean shaderPackInUse) {
        shadowPassTestOverride = shadowPass;
        shaderPackTestOverride = shaderPackInUse;
    }

    private static void ensureIrisProbe() {
        if (probeCompleted) {
            return;
        }
        synchronized (FbxMaterialPolisher.class) {
            if (probeCompleted) {
                return;
            }
            MethodHandles.Lookup lookup = MethodHandles.publicLookup();
            boolean found = false;

            // 1. Official Iris API (shared by Iris and Oculus)
            try {
                Class<?> apiCls = Class.forName("net.irisshaders.iris.api.v0.IrisApi");
                MethodHandle getInstance = lookup.findStatic(apiCls, "getInstance", MethodType.methodType(apiCls));
                Object instance = getInstance.invoke();
                if (instance != null) {
                    irisApiInstance = instance;
                    found = true;
                    try {
                        MethodHandle inUse = lookup.findVirtual(
                                apiCls, "isShaderPackInUse", MethodType.methodType(boolean.class)
                        );
                        irisShaderPackInUseHandle = inUse.asType(MethodType.methodType(boolean.class, Object.class));
                        cachedShaderPackInUse = (boolean) irisShaderPackInUseHandle.invokeExact(instance);
                    } catch (Throwable ignored) {
                    }
                    try {
                        MethodHandle inShadow = lookup.findVirtual(
                                apiCls, "isRenderingShadowPass", MethodType.methodType(boolean.class)
                        );
                        irisApiShadowPassHandle = inShadow.asType(MethodType.methodType(boolean.class, Object.class));
                    } catch (Throwable ignored) {
                    }
                }
            } catch (Throwable ignored) {
            }

            // 2. Modern Iris / Oculus ShadowRenderingState.areShadowsCurrentlyBeingRendered()
            MethodHandle stateHandle = probeStaticBooleanMethod(
                    lookup, "net.irisshaders.iris.shadows.ShadowRenderingState", "areShadowsCurrentlyBeingRendered"
            );
            if (stateHandle == null) {
                stateHandle = probeStaticBooleanMethod(
                        lookup, "net.coderbot.iris.shadows.ShadowRenderingState", "areShadowsCurrentlyBeingRendered"
                );
            }
            if (stateHandle != null) {
                shadowStateActiveHandle = stateHandle;
                found = true;
            }

            // 3. Fallback static boolean field ShadowRenderer.ACTIVE (Iris & legacy Oculus)
            MethodHandle activeField = probeStaticBooleanField(
                    lookup, "net.irisshaders.iris.shadows.ShadowRenderer", "ACTIVE"
            );
            if (activeField == null) {
                activeField = probeStaticBooleanField(
                        lookup, "net.coderbot.iris.shadows.ShadowRenderer", "ACTIVE"
                );
            }
            if (activeField != null) {
                shadowRendererActiveGetter = activeField;
                found = true;
            }

            irisOrOculusDetected = found;
            probeCompleted = true;
        }
    }

    private static @Nullable MethodHandle probeStaticBooleanMethod(
            MethodHandles.Lookup lookup,
            String className,
            String methodName
    ) {
        try {
            Class<?> cls = Class.forName(className);
            return lookup.findStatic(cls, methodName, MethodType.methodType(boolean.class));
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static @Nullable MethodHandle probeStaticBooleanField(
            MethodHandles.Lookup lookup,
            String className,
            String fieldName
    ) {
        try {
            Class<?> cls = Class.forName(className);
            return lookup.findStaticGetter(cls, fieldName, boolean.class);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static int clampChannel(int value) {
        return Math.max(0, Math.min(255, value));
    }
}
