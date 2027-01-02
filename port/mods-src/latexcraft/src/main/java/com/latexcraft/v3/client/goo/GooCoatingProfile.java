package com.latexcraft.v3.client.goo;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.client.fx.CoatingFxState;
import com.latexcraft.v2.effect.EffectMathV2;

/**
 * Pure-Java immutable visual profile driving both Vanilla ({@code HumanoidModel} / armor-overcoat
 * / mob) and FBXCraft ({@code fbxskins} skinned normal-extruded shell + bone-anchored 3D ribbons)
 * goo coating renderers.
 *
 * <p>Contains ZERO Minecraft client or {@code dev.fbxskins.*} imports so every color, intensity,
 * extrusion, scroll, pulse, and cadence calculation is directly unit-tested in JUnit.
 */
public record GooCoatingProfile(
        GooCoatingVariant variant,
        float intensity,
        int amplifier,
        boolean rubberscreenSheen,
        boolean rubberCaged,
        int shellColorArgb,
        int dripFilmColorArgb,
        int specularColorArgb,
        int emissiveColorArgb,
        int ribbonColorArgb,
        float scrollSpeed,
        float fbxExtrusionMeters,
        int dripIntervalTicks,
        int ribbonCount
) {
    /** Bit flags carried across {@link GooCoatingSyncPayload}. */
    public static final int FLAG_RUBBERSCREEN = 1;
    public static final int FLAG_CAGED = 1 << 1;
    public static final int FLAG_MOLTEN_IMMERSION = 1 << 2;
    public static final int FLAG_BIOLUM_IMMERSION = 1 << 3;

    /** Minimum visible intensity while any goo effect is active so coatings never turn invisible. */
    public static final float MIN_ACTIVE_INTENSITY = 0.28f;

    /** Bounds on FBX normal extrusion (meters) to avoid z-fighting while hugging avatar silhouettes. */
    public static final float MIN_FBX_EXTRUSION_M = 0.0042f;
    public static final float MAX_FBX_EXTRUSION_M = 0.0105f;
    public static final float HEAD_EXTRUSION_SCALE = 0.56f;

    /** Bounds on per-avatar 3D dripping goo ribbons. */
    public static final int MIN_RIBBONS = 4;
    public static final int MAX_RIBBONS = 10;

    /** Drip particle cadence bounds (ticks). */
    public static final int MIN_DRIP_INTERVAL_TICKS = 4;
    public static final int MAX_DRIP_INTERVAL_TICKS = 14;

    public static final GooCoatingProfile NONE = new GooCoatingProfile(
            GooCoatingVariant.NONE,
            0.0f,
            0,
            false,
            false,
            0x00000000,
            0x00000000,
            0x00000000,
            0x00000000,
            0x00000000,
            0.0f,
            0.0f,
            0,
            0
    );

    public boolean isVisible() {
        return variant.isVisible() || rubberscreenSheen;
    }

    public boolean hasShell() {
        return variant.isVisible() && ((shellColorArgb >>> 24) > 0);
    }

    public boolean hasEmissivePass() {
        return (variant.isEmissive() || rubberscreenSheen) && ((emissiveColorArgb >>> 24) > 0);
    }

    public boolean hasRibbons() {
        return variant.isVisible() && ribbonCount > 0 && ((ribbonColorArgb >>> 24) > 0);
    }

    /**
     * Resolves a full {@link GooCoatingProfile} from all active local effects and environmental
     * coating flags.
     *
     * <p>Priority order: {@code MOLTEN_LATEX} &gt; explicit {@code BIOLUMINESCENT} &gt;
     * {@code BLACK_GOO} &gt; {@code WHITE_GOO} &gt; standalone {@code rubberscreen}
     * (mapped to translucent neon bioluminescent cyan-violet sheen).
     */
    public static GooCoatingProfile resolve(
            boolean blackGoo,
            int blackTicks,
            int blackAmp,
            boolean whiteGoo,
            int whiteTicks,
            int whiteAmp,
            boolean moltenGoo,
            int moltenTicks,
            int moltenAmp,
            boolean biolumGoo,
            int biolumTicks,
            int biolumAmp,
            boolean rubberscreen,
            int rubberscreenTicks,
            boolean rubberCaged,
            boolean onFire,
            boolean glowingEffect,
            float timeSeconds
    ) {
        // Intuitive elemental synergies:
        // - Ignited black goo glows as molten crimson-black latex!
        // - Glowing effect combined with any goo coating turns into bioluminescent cyan-violet goo!
        boolean effectiveMolten = moltenGoo || (blackGoo && onFire);
        boolean effectiveBiolum = biolumGoo || (glowingEffect && (blackGoo || whiteGoo));

        if (!effectiveMolten && !effectiveBiolum && !blackGoo && !whiteGoo && !rubberscreen) {
            return NONE;
        }

        GooCoatingVariant primary;
        float intensity;
        int amplifier;

        if (effectiveMolten) {
            primary = GooCoatingVariant.MOLTEN_LATEX;
            int ticks = moltenGoo ? moltenTicks : blackTicks;
            amplifier = clampAmplifier(moltenGoo ? moltenAmp : blackAmp);
            intensity = computeIntensity(ticks, LatexV2Contracts.GOO_COATED_DURATION_TICKS, amplifier);
        } else if (effectiveBiolum) {
            primary = GooCoatingVariant.BIOLUMINESCENT;
            int ticks = biolumGoo ? biolumTicks : (blackGoo ? blackTicks : whiteTicks);
            amplifier = clampAmplifier(biolumGoo ? biolumAmp : (blackGoo ? blackAmp : whiteAmp));
            intensity = computeIntensity(ticks, LatexV2Contracts.GOO_COATED_DURATION_TICKS, amplifier);
        } else if (blackGoo) {
            primary = GooCoatingVariant.BLACK_GOO;
            amplifier = clampAmplifier(blackAmp);
            intensity = computeIntensity(blackTicks, LatexV2Contracts.GOO_COATED_DURATION_TICKS, amplifier);
        } else if (whiteGoo) {
            primary = GooCoatingVariant.WHITE_GOO;
            amplifier = clampAmplifier(whiteAmp);
            intensity = computeIntensity(whiteTicks, LatexV2Contracts.GOO_COATED_DURATION_TICKS, amplifier);
        } else {
            // Standalone rubberscreen renders as an airy iridescent neon bioluminescent film
            primary = GooCoatingVariant.BIOLUMINESCENT;
            amplifier = 0;
            intensity = Math.max(0.32f, computeIntensity(rubberscreenTicks, LatexV2Contracts.RUBBERSCREEN_DURATION_TICKS, 0) * 0.62f);
        }

        int flags = (rubberscreen ? FLAG_RUBBERSCREEN : 0)
                | (rubberCaged ? FLAG_CAGED : 0)
                | (moltenGoo ? FLAG_MOLTEN_IMMERSION : 0)
                | (biolumGoo ? FLAG_BIOLUM_IMMERSION : 0);

        return fromResolved(primary, intensity, amplifier, flags, timeSeconds);
    }

    /**
     * Reconstructs a live animated {@link GooCoatingProfile} from a multiplayer-synced variant,
     * intensity, amplifier, and flags snapshot.
     */
    public static GooCoatingProfile fromSynced(
            GooCoatingVariant variant,
            float intensity,
            int amplifier,
            int flags,
            float timeSeconds
    ) {
        if (variant == null) {
            return NONE;
        }
        boolean screen = (flags & FLAG_RUBBERSCREEN) != 0;
        if (!variant.isVisible() && !screen) {
            return NONE;
        }
        GooCoatingVariant effectiveVariant = variant.isVisible() ? variant : GooCoatingVariant.BIOLUMINESCENT;
        float clampedI = clamp01(intensity);
        if (clampedI <= 0.01f) {
            return NONE;
        }
        return fromResolved(effectiveVariant, clampedI, clampAmplifier(amplifier), flags, timeSeconds);
    }

    private static GooCoatingProfile fromResolved(
            GooCoatingVariant variant,
            float intensity,
            int amplifier,
            int flags,
            float timeSeconds
    ) {
        float safeTime = Float.isFinite(timeSeconds) ? timeSeconds : 0.0f;
        float safeIntensity = clamp01(intensity);
        int safeAmp = clampAmplifier(amplifier);
        boolean screen = (flags & FLAG_RUBBERSCREEN) != 0;
        boolean caged = (flags & FLAG_CAGED) != 0;

        float ampBoost = 1.0f + safeAmp * 0.10f;

        // Base goo shell tint (multiplied against our rich variant PNG texture: use near-white
        // tint with variant alpha so handcrafted highlights/veins in the PNG are NEVER double-darkened!)
        float shellAlpha = clamp01(variant.baseShellAlpha() * safeIntensity * Math.min(1.15f, ampBoost));
        int shellTintRgb = (variant == GooCoatingVariant.BLACK_GOO || variant == GooCoatingVariant.MOLTEN_LATEX)
                ? 0xFFFFFF
                : (variant == GooCoatingVariant.WHITE_GOO ? 0xF8FBFF : 0xEAFCFF);
        int shellArgb = withAlpha(shellTintRgb, shellAlpha);

        // Scrolling downward drip curtain pass (slightly softer alpha so overlapping layers build viscous depth)
        float dripAlpha = clamp01(shellAlpha * 0.78f);
        int dripArgb = withAlpha(shellTintRgb, dripAlpha);

        // Wet specular highlight streak pass
        float specAlpha = clamp01(variant.baseSpecularAlpha() * safeIntensity * Math.min(1.22f, ampBoost));
        int specArgb = withAlpha(variant.specularRgb(), specAlpha);

        // Pulsing emissive pass (molten lava-crimson, bioluminescent cyan-violet, or rubberscreen shimmer)
        int emissiveArgb;
        if (variant.isEmissive()) {
            emissiveArgb = computeEmissivePulseArgb(variant, safeIntensity, safeTime);
        } else if (screen) {
            emissiveArgb = CoatingFxState.computeIridescentArgb(safeTime, clamp01(0.46f * safeIntensity));
        } else {
            emissiveArgb = 0x00000000;
        }

        // 3D dripping goo ribbon tint (colored by variant ribbon RGB since goo_coating_ribbon.png is neutral grayscale!)
        int ribbonRgb = variant.isEmissive()
                ? (computeEmissivePulseArgb(variant, 1.0f, safeTime) & 0x00FFFFFF)
                : variant.ribbonRgb();
        float ribbonAlpha = clamp01((0.68f + 0.26f * safeIntensity));
        int ribbonArgb = withAlpha(ribbonRgb, ribbonAlpha);

        float scrollSpeed = variant.scrollSpeed() * (0.85f + 0.30f * safeIntensity + safeAmp * 0.06f);
        float extrusion = computeFbxExtrusion(variant, safeIntensity, safeAmp, false);
        int dripInterval = computeDripIntervalTicks(safeIntensity, safeAmp);
        int ribbons = computeRibbonCount(safeIntensity, safeAmp);

        return new GooCoatingProfile(
                variant,
                safeIntensity,
                safeAmp,
                screen,
                caged,
                shellArgb,
                dripArgb,
                specArgb,
                emissiveArgb,
                ribbonArgb,
                scrollSpeed,
                extrusion,
                dripInterval,
                ribbons
        );
    }

    /**
     * Computes normalized goo intensity in {@code [MIN_ACTIVE_INTENSITY, 1.0f]} from remaining
     * duration and effect amplifier.
     */
    public static float computeIntensity(int remainingTicks, int referenceDurationTicks, int amplifier) {
        if (remainingTicks <= 0) {
            return 0.0f;
        }
        int safeRef = Math.max(1, referenceDurationTicks);
        float base = EffectMathV2.coatingIntensity(remainingTicks, safeRef);
        float ampLift = clampAmplifier(amplifier) * 0.08f;
        return clamp01(Math.max(MIN_ACTIVE_INTENSITY, base + ampLift));
    }

    /**
     * Computes outward surface-normal extrusion in meters for FBXCraft avatar goo shells.
     * Reduced on head/face bones so eyes, eyelashes, and facial expressions stay razor-sharp.
     */
    public static float computeFbxExtrusion(
            GooCoatingVariant variant,
            float intensity,
            int amplifier,
            boolean isHeadBone
    ) {
        if (variant == null || !variant.isVisible()) {
            return 0.0f;
        }
        float safeI = clamp01(intensity);
        int safeAmp = clampAmplifier(amplifier);
        float raw = variant.baseExtrusionMeters() * (0.76f + 0.34f * safeI + safeAmp * 0.08f);
        if (isHeadBone) {
            raw *= HEAD_EXTRUSION_SCALE;
        }
        return Math.max(MIN_FBX_EXTRUSION_M * (isHeadBone ? HEAD_EXTRUSION_SCALE : 1.0f),
                Math.min(MAX_FBX_EXTRUSION_M, raw));
    }

    /**
     * Computes vertical UV scroll offset in {@code [0.0f, 1.0f)} advancing smoothly with time so
     * viscous drips flow downward cleanly across both vanilla and FBX meshes.
     */
    public static float computeVerticalScroll(float timeSeconds, float scrollSpeed) {
        if (!Float.isFinite(timeSeconds) || !Float.isFinite(scrollSpeed) || scrollSpeed <= 0.0f) {
            return 0.0f;
        }
        float raw = (timeSeconds * scrollSpeed) % 1.0f;
        return raw < 0.0f ? raw + 1.0f : raw;
    }

    /**
     * Computes smooth pulsing emissive ARGB for glowing variants ({@code MOLTEN_LATEX} crimson-amber
     * magma pulse, {@code BIOLUMINESCENT} neon cyan-violet wave).
     */
    public static int computeEmissivePulseArgb(
            GooCoatingVariant variant,
            float intensity,
            float timeSeconds
    ) {
        if (variant == null || !variant.isEmissive()) {
            return 0x00000000;
        }
        float safeTime = Float.isFinite(timeSeconds) ? timeSeconds : 0.0f;
        float safeI = clamp01(intensity);
        float freq = variant == GooCoatingVariant.MOLTEN_LATEX ? 2.6f : 2.1f;
        float wave = 0.5f + 0.5f * (float) Math.sin(safeTime * freq);
        int c0 = variant.emissiveRgb();
        int c1 = variant.secondaryEmissiveRgb();
        int r = lerpChannel((c0 >>> 16) & 0xFF, (c1 >>> 16) & 0xFF, wave);
        int g = lerpChannel((c0 >>> 8) & 0xFF, (c1 >>> 8) & 0xFF, wave);
        int b = lerpChannel(c0 & 0xFF, c1 & 0xFF, wave);
        float alphaPulse = 0.78f + 0.22f * (float) Math.sin(safeTime * (freq * 1.35f) + 0.7f);
        float alpha = clamp01(variant.baseEmissiveAlpha() * safeI * alphaPulse);
        return (clampByte(Math.round(alpha * 255.0f)) << 24) | (r << 16) | (g << 8) | b;
    }

    /**
     * Computes periodic downward drip stretch progress in {@code [0.0f, 1.0f)} for 3D hanging goo
     * ribbon {@code ribbonIndex} so each limb drips asynchronously and organically.
     */
    public static float computeRibbonCycle(float timeSeconds, int ribbonIndex, float scrollSpeed) {
        float safeTime = Float.isFinite(timeSeconds) ? timeSeconds : 0.0f;
        float speed = Float.isFinite(scrollSpeed) && scrollSpeed > 0.01f ? scrollSpeed : 0.22f;
        float phase = (ribbonIndex * 0.37f) % 1.0f;
        float raw = (safeTime * (speed * 1.85f) + phase) % 1.0f;
        return raw < 0.0f ? raw + 1.0f : raw;
    }

    /** Computes drip particle spawn cadence in ticks from intensity &amp; amplifier. */
    public static int computeDripIntervalTicks(float intensity, int amplifier) {
        float safeI = clamp01(intensity);
        int safeAmp = clampAmplifier(amplifier);
        float factor = clamp01(safeI * 0.80f + safeAmp * 0.08f);
        int span = MAX_DRIP_INTERVAL_TICKS - MIN_DRIP_INTERVAL_TICKS;
        int interval = MAX_DRIP_INTERVAL_TICKS - Math.round(factor * span);
        return Math.max(MIN_DRIP_INTERVAL_TICKS, Math.min(MAX_DRIP_INTERVAL_TICKS, interval));
    }

    /** Computes number of 3D bone/limb-anchored dripping goo ribbons ({@code 4..10}). */
    public static int computeRibbonCount(float intensity, int amplifier) {
        float safeI = clamp01(intensity);
        int safeAmp = clampAmplifier(amplifier);
        int count = MIN_RIBBONS + Math.round(safeI * 4.0f) + Math.min(2, safeAmp);
        return Math.max(MIN_RIBBONS, Math.min(MAX_RIBBONS, count));
    }

    public static int withAlpha(int rgb, float alpha) {
        int a = clampByte(Math.round(clamp01(alpha) * 255.0f));
        return (a << 24) | (rgb & 0x00FFFFFF);
    }

    private static int clampAmplifier(int amp) {
        return Math.max(0, Math.min(4, amp));
    }

    private static int lerpChannel(int c0, int c1, float t) {
        return clampByte(Math.round(c0 + (c1 - c0) * clamp01(t)));
    }

    private static int clampByte(int v) {
        return Math.max(0, Math.min(255, v));
    }

    private static float clamp01(float v) {
        if (!Float.isFinite(v)) {
            return 0.0f;
        }
        return Math.max(0.0f, Math.min(1.0f, v));
    }
}
