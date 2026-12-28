package com.oalgocraft.neuraltex.math;

/**
 * Mathematically 100% seamless procedural noise and cellular primitives using:
 * <ul>
 *   <li>4D Clifford-torus embedding {@code (R cos 2πu, R sin 2πu, R cos 2πv, R sin 2πv)} for
 *       continuous fBm, ridged multifractal, and domain-warped fields.</li>
 *   <li>Exact modular lattice wrap-around for periodic Worley/Voronoi cellular fractures,
 *       pebbles, crystal facets, and masonry bonds.</li>
 * </ul>
 * Every function satisfies {@code f(u + 1, v) == f(u, v)} and {@code f(u, v + 1) == f(u, v)}
 * identically across all tile boundaries and corners.
 */
public final class ToroidalNoise4D {
    public static final double TAU = Math.PI * 2.0;
    private static final float INV_TAU_F = (float) (1.0 / (Math.PI * 2.0));

    private ToroidalNoise4D() {}

    /** Fast deterministic integer avalanche hash returning float in [0, 1). */
    public static float hash4(int x, int y, int z, int w, int seed) {
        int h = x * 0x27d4eb2d ^ y * 0x165667b1 ^ z * 0x85ebca6b ^ w * 0xc2b2ae35 ^ (seed * 0x9e3779b9);
        h ^= (h >>> 15);
        h *= 0x2c1b3c6d;
        h ^= (h >>> 12);
        h *= 0x297a2d39;
        h ^= (h >>> 15);
        return (h & 0x00FFFFFF) * (1.0f / 16777216.0f);
    }

    public static float hash2(int x, int y, int seed) {
        int h = x * 0x27d4eb2d ^ y * 0x165667b1 ^ (seed * 0x9e3779b9);
        h ^= (h >>> 15);
        h *= 0x85ebca6b;
        h ^= (h >>> 13);
        h *= 0xc2b2ae35;
        h ^= (h >>> 16);
        return (h & 0x00FFFFFF) * (1.0f / 16777216.0f);
    }

    private static float fade(float t) {
        return t * t * t * (t * (t * 6.0f - 15.0f) + 10.0f);
    }

    private static float lerp(float a, float b, float t) {
        return a + (b - a) * t;
    }

    /** Smooth C2-continuous 4D value noise in [0, 1]. */
    public static float value4D(float x, float y, float z, float w, int seed) {
        int x0 = (int) Math.floor(x);
        int y0 = (int) Math.floor(y);
        int z0 = (int) Math.floor(z);
        int w0 = (int) Math.floor(w);
        float fx = fade(x - x0);
        float fy = fade(y - y0);
        float fz = fade(z - z0);
        float fw = fade(w - w0);

        int x1 = x0 + 1;
        int y1 = y0 + 1;
        int z1 = z0 + 1;
        int w1 = w0 + 1;

        float n0000 = hash4(x0, y0, z0, w0, seed);
        float n1000 = hash4(x1, y0, z0, w0, seed);
        float n0100 = hash4(x0, y1, z0, w0, seed);
        float n1100 = hash4(x1, y1, z0, w0, seed);
        float n0010 = hash4(x0, y0, z1, w0, seed);
        float n1010 = hash4(x1, y0, z1, w0, seed);
        float n0110 = hash4(x0, y1, z1, w0, seed);
        float n1110 = hash4(x1, y1, z1, w0, seed);

        float n0001 = hash4(x0, y0, z0, w1, seed);
        float n1001 = hash4(x1, y0, z0, w1, seed);
        float n0101 = hash4(x0, y1, z0, w1, seed);
        float n1101 = hash4(x1, y1, z0, w1, seed);
        float n0011 = hash4(x0, y0, z1, w1, seed);
        float n1011 = hash4(x1, y0, z1, w1, seed);
        float n0111 = hash4(x0, y1, z1, w1, seed);
        float n1111 = hash4(x1, y1, z1, w1, seed);

        float nx000 = lerp(n0000, n1000, fx);
        float nx100 = lerp(n0100, n1100, fx);
        float nx010 = lerp(n0010, n1010, fx);
        float nx110 = lerp(n0110, n1110, fx);
        float nx001 = lerp(n0001, n1001, fx);
        float nx101 = lerp(n0101, n1101, fx);
        float nx011 = lerp(n0011, n1011, fx);
        float nx111 = lerp(n0111, n1111, fx);

        float nxy00 = lerp(nx000, nx100, fy);
        float nxy10 = lerp(nx010, nx110, fy);
        float nxy01 = lerp(nx001, nx101, fy);
        float nxy11 = lerp(nx011, nx111, fy);

        float nxyz0 = lerp(nxy00, nxy10, fz);
        float nxyz1 = lerp(nxy01, nxy11, fz);
        return lerp(nxyz0, nxyz1, fw);
    }

    /** Single octave of 4D Clifford-torus seamless noise in [0, 1] with exact period 1 in u and v. */
    public static float torusSample(float u, float v, float freqU, float freqV, int seed) {
        double au = u * TAU;
        double av = v * TAU;
        float ru = freqU * INV_TAU_F;
        float rv = freqV * INV_TAU_F;
        float x = (float) Math.cos(au) * ru;
        float y = (float) Math.sin(au) * ru;
        float z = (float) Math.cos(av) * rv;
        float w = (float) Math.sin(av) * rv;
        return value4D(x, y, z, w, seed);
    }

    /** Multi-octave seamless 4D-torus fBm in [0, 1]. */
    public static float fbmTorus(float u, float v, float baseFreqU, float baseFreqV,
                                 int octaves, float lacunarity, float gain, int seed) {
        float sum = 0.0f;
        float amp = 1.0f;
        float norm = 0.0f;
        float fu = baseFreqU;
        float fv = baseFreqV;
        for (int i = 0; i < octaves; i++) {
            sum += torusSample(u, v, fu, fv, seed + i * 1013) * amp;
            norm += amp;
            fu *= lacunarity;
            fv *= lacunarity;
            amp *= gain;
        }
        return sum / norm;
    }

    /** Multi-octave seamless ridged multifractal in [0, 1] (ideal for stratified rock & mineral fractures). */
    public static float ridgedTorus(float u, float v, float baseFreqU, float baseFreqV,
                                    int octaves, float lacunarity, float gain, int seed) {
        float sum = 0.0f;
        float amp = 1.0f;
        float norm = 0.0f;
        float weight = 1.0f;
        float fu = baseFreqU;
        float fv = baseFreqV;
        for (int i = 0; i < octaves; i++) {
            float n = torusSample(u, v, fu, fv, seed + i * 2027);
            float ridge = 1.0f - Math.abs(n * 2.0f - 1.0f);
            ridge = ridge * ridge * weight;
            weight = clamp01(ridge * 1.4f);
            sum += ridge * amp;
            norm += amp;
            fu *= lacunarity;
            fv *= lacunarity;
            amp *= gain;
        }
        return clamp01(sum / norm);
    }

    /** Domain-warped seamless geological strata / metamorphic stone field in [0, 1]. */
    public static float warpedRockTorus(float u, float v, float baseFreq, int seed) {
        float wu = fbmTorus(u, v, baseFreq, baseFreq, 3, 2.0f, 0.5f, seed + 17) - 0.5f;
        float wv = fbmTorus(u, v, baseFreq, baseFreq, 3, 2.0f, 0.5f, seed + 53) - 0.5f;
        float du = wrap01(u + wu * 0.14f);
        float dv = wrap01(v + wv * 0.14f);
        float r = ridgedTorus(du, dv, baseFreq * 1.5f, baseFreq * 1.5f, 4, 2.05f, 0.52f, seed + 97);
        float f = fbmTorus(du, dv, baseFreq * 2.0f, baseFreq * 2.0f, 4, 2.1f, 0.48f, seed + 193);
        return clamp01(0.58f * r + 0.42f * f);
    }

    /**
     * Exact periodic 2D Worley/Voronoi cellular generator.
     * Writes into {@code out4}: [0]=F1, [1]=F2, [2]=edgeDist (F2-F1), [3]=cellIdHash in [0,1).
     */
    public static void worleyTorus(float u, float v, int cellsX, int cellsY, float jitter, int seed, float[] out4) {
        float px = wrap01(u) * cellsX;
        float py = wrap01(v) * cellsY;
        int ix = (int) Math.floor(px);
        int iy = (int) Math.floor(py);

        float f1 = 1e9f;
        float f2 = 1e9f;
        float bestId = 0.0f;

        for (int dy = -1; dy <= 1; dy++) {
            int cy = Math.floorMod(iy + dy, cellsY);
            for (int dx = -1; dx <= 1; dx++) {
                int cx = Math.floorMod(ix + dx, cellsX);
                float jx = (hash2(cx, cy, seed) - 0.5f) * jitter + 0.5f;
                float jy = (hash2(cx, cy, seed + 7919) - 0.5f) * jitter + 0.5f;
                float rx = (ix + dx) + jx - px;
                float ry = (iy + dy) + jy - py;
                float d2 = rx * rx + ry * ry;
                if (d2 < f1) {
                    f2 = f1;
                    f1 = d2;
                    bestId = hash2(cx, cy, seed + 15485);
                } else if (d2 < f2) {
                    f2 = d2;
                }
            }
        }
        float d1 = (float) Math.sqrt(f1);
        float d2 = (float) Math.sqrt(f2);
        out4[0] = d1;
        out4[1] = d2;
        out4[2] = Math.max(0.0f, d2 - d1);
        out4[3] = bestId;
    }

    /**
     * Seamless running-bond brick / ashlar masonry pattern.
     * Writes into {@code out3}: [0]=beveled height in [0,1], [1]=mortarMask (1=mortar,0=brick), [2]=brickIdHash.
     */
    public static void brickBondTorus(float u, float v, int cols, int rows, float mortarW, int seed, float[] out3) {
        float vy = wrap01(v) * rows;
        int row = Math.floorMod((int) Math.floor(vy), rows);
        float rowOff = (row & 1) == 1 ? 0.5f : 0.0f;
        float ux = wrap01(u + rowOff / cols) * cols;
        int col = Math.floorMod((int) Math.floor(ux), cols);

        float fu = ux - (float) Math.floor(ux);
        float fv = vy - (float) Math.floor(vy);

        float edgeU = Math.min(fu, 1.0f - fu);
        float edgeV = Math.min(fv, 1.0f - fv);
        float aspect = (float) cols / (float) rows;
        float dist = Math.min(edgeU, edgeV * aspect);

        float mortar = 1.0f - smoothstep(mortarW * 0.6f, mortarW * 1.4f, dist);
        float bevel = smoothstep(mortarW * 0.8f, mortarW * 3.8f, dist);
        float id = hash2(col, row, seed);
        out3[0] = bevel * (0.88f + 0.12f * id);
        out3[1] = mortar;
        out3[2] = id;
    }

    public static float wrap01(float x) {
        float r = x - (float) Math.floor(x);
        return r < 0.0f ? r + 1.0f : r;
    }

    public static float clamp01(float x) {
        return x < 0.0f ? 0.0f : (Math.min(x, 1.0f));
    }

    public static float smoothstep(float e0, float e1, float x) {
        float t = clamp01((x - e0) / Math.max(e1 - e0, 1e-6f));
        return t * t * (3.0f - 2.0f * t);
    }
}
