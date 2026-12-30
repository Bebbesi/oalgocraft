package com.latexcraft.v2.client.sky;

import org.joml.Vector3f;
import org.joml.Vector4f;

/**
 * Pure-math color, elevation, and phase calculations for the Latex Dimension warm rosy sunset
 * skybox and twilight cycle.
 *
 * <p>Kept free of Minecraft runtime state so deterministic sky invariants can be verified in
 * headless JUnit tests as well as used per-frame by {@link LatexDimensionSkyRenderer}.
 */
public final class LatexSkyMath {

    /** Full Minecraft day/night cycle length in ticks. */
    public static final long DAY_CYCLE_TICKS = 24000L;

    /** Start of canonical nighttime window in ticks (dusk settled). */
    public static final long NIGHT_START_TICK = 13000L;

    /** End of canonical nighttime window in ticks (pre-dawn). */
    public static final long NIGHT_END_TICK = 23000L;

    // Warm rosy sunset daytime palette (RGB 0..1)
    public static final float DAY_ZENITH_R = 0.80f;
    public static final float DAY_ZENITH_G = 0.45f;
    public static final float DAY_ZENITH_B = 0.68f;

    public static final float DAY_MID_R = 0.957f; // #f497b6
    public static final float DAY_MID_G = 0.592f;
    public static final float DAY_MID_B = 0.714f;

    public static final float DAY_HORIZON_R = 1.00f; // warm peach-rose glow #ffbca6
    public static final float DAY_HORIZON_G = 0.737f;
    public static final float DAY_HORIZON_B = 0.651f;

    // Velvety rose-plum nighttime twilight palette (RGB 0..1)
    public static final float NIGHT_ZENITH_R = 0.105f; // #1b0c24
    public static final float NIGHT_ZENITH_G = 0.047f;
    public static final float NIGHT_ZENITH_B = 0.141f;

    public static final float NIGHT_MID_R = 0.245f; // #3f183e
    public static final float NIGHT_MID_G = 0.094f;
    public static final float NIGHT_MID_B = 0.243f;

    public static final float NIGHT_HORIZON_R = 0.485f; // warm magenta horizon glow #7c2455
    public static final float NIGHT_HORIZON_G = 0.141f;
    public static final float NIGHT_HORIZON_B = 0.333f;

    private LatexSkyMath() {}

    /**
     * Computes a smooth daylight blend factor in {@code [0, 1]} from MC 26.4 {@code SkyRenderState.sunAngle}
     * (in radians, where {@code 0} is solar noon, {@code PI/2} is sunset, {@code PI} is midnight,
     * and {@code 3*PI/2} is sunrise).
     *
     * <p>{@code 1.0} represents full warm rosy sunset daylight; {@code 0.0} represents velvety
     * rose-plum midnight twilight.
     */
    public static float daylightFromSunAngle(float sunAngleRadians) {
        float sunHeight = (float) Math.cos(sunAngleRadians);
        return smoothstep(-0.22f, 0.28f, sunHeight);
    }

    /**
     * Computes sunset/sunrise horizon flare intensity in {@code [0, 1]}, staying warmly glowing
     * throughout daytime and peaking along the golden-rose twilight band.
     */
    public static float sunsetGlowStrength(float sunAngleRadians) {
        float sunHeight = (float) Math.cos(sunAngleRadians);
        float day = smoothstep(-0.22f, 0.28f, sunHeight);
        float horizonBand = 1.0f - Math.min(1.0f, Math.abs(sunHeight) / 0.48f);
        float peak = horizonBand * horizonBand;
        return clamp01(0.45f * day + 0.55f * peak + 0.18f * (1.0f - day));
    }

    /**
     * Computes star visibility in {@code [0, 1]} from {@code sunAngleRadians} and vanilla
     * {@code starBrightness}, keeping twilight stars softly visible even under rose haze.
     */
    public static float starVisibility(float sunAngleRadians, float vanillaStarBrightness) {
        float night = 1.0f - daylightFromSunAngle(sunAngleRadians);
        float base = Math.max(vanillaStarBrightness, night * 0.92f);
        return clamp01(base * (0.35f + 0.65f * night));
    }

    /**
     * Computes upper-dome rose-violet nebula ribbon opacity: subtle pearlescent veil by day,
     * luminous surreal aurora ribbons at night.
     */
    public static float nebulaRibbonAlpha(float sunAngleRadians) {
        float night = 1.0f - daylightFromSunAngle(sunAngleRadians);
        return lerp(0.24f, 0.72f, night);
    }

    /** Writes the zenith dome RGB color into {@code out} for the given {@code dayFactor}. */
    public static Vector3f zenithColor(float dayFactor, Vector3f out) {
        float d = clamp01(dayFactor);
        return out.set(
                lerp(NIGHT_ZENITH_R, DAY_ZENITH_R, d),
                lerp(NIGHT_ZENITH_G, DAY_ZENITH_G, d),
                lerp(NIGHT_ZENITH_B, DAY_ZENITH_B, d)
        );
    }

    /** Writes the mid-sky dome RGB color into {@code out} for the given {@code dayFactor}. */
    public static Vector3f midSkyColor(float dayFactor, Vector3f out) {
        float d = clamp01(dayFactor);
        return out.set(
                lerp(NIGHT_MID_R, DAY_MID_R, d),
                lerp(NIGHT_MID_G, DAY_MID_G, d),
                lerp(NIGHT_MID_B, DAY_MID_B, d)
        );
    }

    /** Writes the horizon glow RGBA color into {@code out} for the given {@code dayFactor} and {@code alpha}. */
    public static Vector4f horizonGlowColor(float dayFactor, float alpha, Vector4f out) {
        float d = clamp01(dayFactor);
        return out.set(
                lerp(NIGHT_HORIZON_R, DAY_HORIZON_R, d),
                lerp(NIGHT_HORIZON_G, DAY_HORIZON_G, d),
                lerp(NIGHT_HORIZON_B, DAY_HORIZON_B, d),
                clamp01(alpha)
        );
    }

    /** Returns normalized time-of-day in {@code [0, 24000)}. */
    public static long normalizeTimeOfDay(long clockTicks) {
        return Math.floorMod(clockTicks, DAY_CYCLE_TICKS);
    }

    /** Returns {@code true} when {@code clockTicks} lies inside the canonical night window {@code [13000, 23000]}. */
    public static boolean isNightTime(long clockTicks) {
        long tod = normalizeTimeOfDay(clockTicks);
        return tod >= NIGHT_START_TICK && tod <= NIGHT_END_TICK;
    }

    /**
     * Smooth night intensity factor in {@code [0, 1]} for falling goo-orb FX:
     * {@code 0} during daytime, smoothly ramping across dusk/dawn, and {@code 1} through deep night.
     */
    public static float nightRainIntensity(long clockTicks) {
        long tod = normalizeTimeOfDay(clockTicks);
        if (tod < NIGHT_START_TICK || tod > NIGHT_END_TICK) {
            return 0.0f;
        }
        if (tod < NIGHT_START_TICK + 600L) {
            return smoothstep(0.0f, 600.0f, (float) (tod - NIGHT_START_TICK));
        }
        if (tod > NIGHT_END_TICK - 600L) {
            return smoothstep(0.0f, 600.0f, (float) (NIGHT_END_TICK - tod));
        }
        return 1.0f;
    }

    public static float smoothstep(float edge0, float edge1, float x) {
        if (edge1 <= edge0) {
            return x < edge0 ? 0.0f : 1.0f;
        }
        float t = clamp01((x - edge0) / (edge1 - edge0));
        return t * t * (3.0f - 2.0f * t);
    }

    public static float lerp(float a, float b, float t) {
        return a + (b - a) * t;
    }

    public static float clamp01(float v) {
        return Math.max(0.0f, Math.min(1.0f, v));
    }
}
