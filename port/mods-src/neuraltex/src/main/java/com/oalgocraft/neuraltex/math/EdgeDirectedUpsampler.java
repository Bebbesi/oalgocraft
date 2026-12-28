package com.oalgocraft.neuraltex.math;

/**
 * 100% periodic (toroidal-wrapping) Structure-Aware Edge-Directed Subpixel Upsampler.
 *
 * <p>Solves the fundamental 16x16 -> 256x256 Minecraft texture problem:
 * <ul>
 *   <li>Standard bicubic / Catmull-Rom smears every 1-pixel material boundary (book spines,
 *       diamond ore crystals, crafting table tools, glowstone facets, leaf edges) into a blurry
 *       16-texel fog.</li>
 *   <li>Nearest-neighbor leaves giant staircase squares.</li>
 *   <li>This upsampler resolves horizontal, vertical, and 45-degree diagonal material edges using
 *       perceptual color differences, sharpening true material transitions into crisp ~2.5-texel
 *       anti-aliased bevels while smoothly interpolating shading inside flat regions — plus optional
 *       toroidal organic contour warp for natural rocks, ore veins, crystals, and leaves.</li>
 * </ul>
 */
public final class EdgeDirectedUpsampler {

    private EdgeDirectedUpsampler() {}

    /**
     * Reconstructs sharp, edge-directed, 100% tileable RGB + organic cutout/translucent alpha +
     * per-texel material boundary mask {@code outEdge} (in {@code [0..1]}).
     *
     * @param warpSrcPx     organic toroidal displacement in source-pixel units (0.0 for straight
     *                      crafted/architectural geometry, 0.12-0.18 for organic stone/ore/leaves)
     * @param edgeHalfWidth sharp transition half-width in source pixels (0.08-0.12 gives crisp
     *                      2-3 texel bevels at 256x256 without jagged aliasing)
     * @param seed          deterministic toroidal warp seed
     */
    public static void sampleEdgePreserving(
            int[] srcArgb,
            int srcW,
            int srcH,
            int outW,
            int outH,
            float warpSrcPx,
            float edgeHalfWidth,
            int seed,
            float[] outR,
            float[] outG,
            float[] outB,
            int[] outA,
            float[] outEdge) {

        int sn = srcW * srcH;
        float[] sR = new float[sn];
        float[] sG = new float[sn];
        float[] sB = new float[sn];
        float[] sA = new float[sn];
        boolean hasPartialAlpha = false;
        boolean hasCutoutAlpha = false;

        for (int i = 0; i < sn; i++) {
            int p = srcArgb[i];
            int a = (p >>> 24) & 0xFF;
            if (a > 8 && a < 247) {
                hasPartialAlpha = true;
            } else if (a <= 8) {
                hasCutoutAlpha = true;
            }
            sA[i] = a * (1.0f / 255.0f);
            sR[i] = ((p >>> 16) & 0xFF) * (1.0f / 255.0f);
            sG[i] = ((p >>> 8) & 0xFF) * (1.0f / 255.0f);
            sB[i] = (p & 0xFF) * (1.0f / 255.0f);
        }

        // Separate-Alpha Pipeline (inspired by TextureUpscaler):
        // 1) Multi-pass color dilation fills transparent texels with nearest opaque RGB so
        //    opaque edges NEVER bleed black fringes during RGB reconstruction.
        // 2) RGB is reconstructed completely independently of alpha.
        // 3) Alpha mask is reconstructed in its own dedicated pass with crisp edge preservation
        //    so isolated 1-pixel holes stay alpha=0 and botanical cutouts stay crisp & organic!
        if (hasCutoutAlpha) {
            float[] curR = sR.clone();
            float[] curG = sG.clone();
            float[] curB = sB.clone();
            float[] curA = sA.clone();
            for (int pass = 0; pass < 3; pass++) {
                float[] nxtR = curR.clone();
                float[] nxtG = curG.clone();
                float[] nxtB = curB.clone();
                float[] nxtA = curA.clone();
                for (int y = 0; y < srcH; y++) {
                    int ym = (y - 1 + srcH) % srcH;
                    int yp = (y + 1) % srcH;
                    for (int x = 0; x < srcW; x++) {
                        int idx = y * srcW + x;
                        if (curA[idx] > 0.05f) continue;
                        int xm = (x - 1 + srcW) % srcW;
                        int xp = (x + 1) % srcW;
                        float wSum = 0.0f, rSum = 0.0f, gSum = 0.0f, bSum = 0.0f;
                        int[] nIdx = {
                                ym * srcW + x, yp * srcW + x, y * srcW + xm, y * srcW + xp,
                                ym * srcW + xm, ym * srcW + xp, yp * srcW + xm, yp * srcW + xp
                        };
                        for (int k = 0; k < 8; k++) {
                            int ni = nIdx[k];
                            float wa = curA[ni];
                            if (wa > 0.25f) {
                                float w = (k < 4 ? 1.0f : 0.7f) * wa;
                                wSum += w;
                                rSum += curR[ni] * w;
                                gSum += curG[ni] * w;
                                bSum += curB[ni] * w;
                            }
                        }
                        if (wSum > 0.0f) {
                            nxtR[idx] = rSum / wSum;
                            nxtG[idx] = gSum / wSum;
                            nxtB[idx] = bSum / wSum;
                            nxtA[idx] = 0.5f;
                        }
                    }
                }
                curR = nxtR;
                curG = nxtG;
                curB = nxtB;
                curA = nxtA;
            }
            sR = curR;
            sG = curG;
            sB = curB;
        }

        boolean doWarp = warpSrcPx > 1e-4f && outW >= 32;
        float invOutW = 1.0f / outW;
        float invOutH = 1.0f / outH;
        float minW = Math.max(0.05f, Math.min(0.45f, edgeHalfWidth));

        for (int y = 0; y < outH; y++) {
            float v = (y + 0.5f) * invOutH;
            int rowOff = y * outW;
            for (int x = 0; x < outW; x++) {
                float u = (x + 0.5f) * invOutW;
                int idx = rowOff + x;

                float su = u;
                float sv = v;
                if (doWarp) {
                    float wu = (ToroidalNoise4D.fbmTorus(u, v, 8.0f, 8.0f, 2, 2.0f, 0.5f, seed + 19) - 0.5f) * 2.0f;
                    float wv = (ToroidalNoise4D.fbmTorus(u, v, 8.0f, 8.0f, 2, 2.0f, 0.5f, seed + 73) - 0.5f) * 2.0f;
                    su = ToroidalNoise4D.wrap01(u + (wu * warpSrcPx) / srcW);
                    sv = ToroidalNoise4D.wrap01(v + (wv * warpSrcPx) / srcH);
                }

                // Dual-cell coordinate centered on texel centers (0.5..srcW-0.5)
                float px = su * srcW - 0.5f;
                float py = sv * srcH - 0.5f;
                int x0i = (int) Math.floor(px);
                int y0i = (int) Math.floor(py);
                float fx = px - x0i;
                float fy = py - y0i;

                int x0 = Math.floorMod(x0i, srcW);
                int x1 = Math.floorMod(x0i + 1, srcW);
                int y0 = Math.floorMod(y0i, srcH);
                int y1 = Math.floorMod(y0i + 1, srcH);

                int i00 = y0 * srcW + x0;
                int i10 = y0 * srcW + x1;
                int i01 = y1 * srcW + x0;
                int i11 = y1 * srcW + x1;

                float r00 = sR[i00], g00 = sG[i00], b00 = sB[i00], a00 = sA[i00];
                float r10 = sR[i10], g10 = sG[i10], b10 = sB[i10], a10 = sA[i10];
                float r01 = sR[i01], g01 = sG[i01], b01 = sB[i01], a01 = sA[i01];
                float r11 = sR[i11], g11 = sG[i11], b11 = sB[i11], a11 = sA[i11];

                // Pure RGB perceptual distances (alpha separated so transparent boundaries never corrupt RGB!)
                float dTop = rgbDist(r00, g00, b00, r10, g10, b10);
                float dBot = rgbDist(r01, g01, b01, r11, g11, b11);
                float dLeft = rgbDist(r00, g00, b00, r01, g01, b01);
                float dRight = rgbDist(r10, g10, b10, r11, g11, b11);
                float dDiagMain = rgbDist(r00, g00, b00, r11, g11, b11);
                float dDiagAnti = rgbDist(r10, g10, b10, r01, g01, b01);

                float edgeH = Math.max(dTop, dBot);
                float edgeV = Math.max(dLeft, dRight);
                float maxEdge = Math.max(edgeH, edgeV);

                float outRf, outGf, outBf;
                float boundarySignal = 0.0f;

                boolean trueDiagMain = maxEdge > 0.14f && dDiagMain < dDiagAnti * 0.55f && dDiagAnti > 0.18f
                        && dTop > 0.12f && dBot > 0.12f && dLeft > 0.12f && dRight > 0.12f;
                boolean trueDiagAnti = maxEdge > 0.14f && dDiagAnti < dDiagMain * 0.55f && dDiagMain > 0.18f
                        && dTop > 0.12f && dBot > 0.12f && dLeft > 0.12f && dRight > 0.12f;

                if (trueDiagMain) {
                    float diagDist = fx - fy;
                    float w = lerp(0.45f, minW * 1.15f, clamp01((dDiagAnti - 0.14f) / 0.28f));
                    float tDiag = clamp01(0.5f * (fx + fy));
                    float dmR = lerp(r00, r11, tDiag);
                    float dmG = lerp(g00, g11, tDiag);
                    float dmB = lerp(b00, b11, tDiag);

                    if (diagDist >= 0.0f) {
                        float s = ToroidalNoise4D.smoothstep(0.5f - w, 0.5f + w, diagDist);
                        outRf = lerp(dmR, r10, s);
                        outGf = lerp(dmG, g10, s);
                        outBf = lerp(dmB, b10, s);
                        boundarySignal = (1.0f - Math.abs(s * 2.0f - 1.0f)) * clamp01(dDiagAnti * 1.8f);
                    } else {
                        float s = ToroidalNoise4D.smoothstep(0.5f - w, 0.5f + w, -diagDist);
                        outRf = lerp(dmR, r01, s);
                        outGf = lerp(dmG, g01, s);
                        outBf = lerp(dmB, b01, s);
                        boundarySignal = (1.0f - Math.abs(s * 2.0f - 1.0f)) * clamp01(dDiagAnti * 1.8f);
                    }
                } else if (trueDiagAnti) {
                    float diagDist = (fx + fy) - 1.0f;
                    float w = lerp(0.45f, minW * 1.15f, clamp01((dDiagMain - 0.14f) / 0.28f));
                    float tDiag = clamp01(0.5f * ((1.0f - fx) + fy));
                    float daR = lerp(r10, r01, tDiag);
                    float daG = lerp(g10, g01, tDiag);
                    float daB = lerp(b10, b01, tDiag);

                    if (diagDist >= 0.0f) {
                        float s = ToroidalNoise4D.smoothstep(0.5f - w, 0.5f + w, diagDist);
                        outRf = lerp(daR, r11, s);
                        outGf = lerp(daG, g11, s);
                        outBf = lerp(daB, b11, s);
                        boundarySignal = (1.0f - Math.abs(s * 2.0f - 1.0f)) * clamp01(dDiagMain * 1.8f);
                    } else {
                        float s = ToroidalNoise4D.smoothstep(0.5f - w, 0.5f + w, -diagDist);
                        outRf = lerp(daR, r00, s);
                        outGf = lerp(daG, g00, s);
                        outBf = lerp(daB, b00, s);
                        boundarySignal = (1.0f - Math.abs(s * 2.0f - 1.0f)) * clamp01(dDiagMain * 1.8f);
                    }
                } else {
                    float sharpX = clamp01((edgeH - 0.07f) / 0.22f);
                    float sharpY = clamp01((edgeV - 0.07f) / 0.22f);
                    float wx = lerp(0.50f, minW, sharpX);
                    float wy = lerp(0.50f, minW, sharpY);

                    float tx = sharpX > 0.01f ? ToroidalNoise4D.smoothstep(0.5f - wx, 0.5f + wx, fx) : fx;
                    float ty = sharpY > 0.01f ? ToroidalNoise4D.smoothstep(0.5f - wy, 0.5f + wy, fy) : fy;

                    float topR = lerp(r00, r10, tx);
                    float topG = lerp(g00, g10, tx);
                    float topB = lerp(b00, b10, tx);

                    float botR = lerp(r01, r11, tx);
                    float botG = lerp(g01, g11, tx);
                    float botB = lerp(b01, b11, tx);

                    outRf = lerp(topR, botR, ty);
                    outGf = lerp(topG, botG, ty);
                    outBf = lerp(topB, botB, ty);

                    float bx = (1.0f - Math.abs(tx * 2.0f - 1.0f)) * sharpX;
                    float by = (1.0f - Math.abs(ty * 2.0f - 1.0f)) * sharpY;
                    boundarySignal = Math.max(bx, by) * clamp01(maxEdge * 1.6f);
                }

                // Independent Alpha Mask Reconstruction (CopyOpacity stage):
                // Uses tight edge transition (0.055) for crisp cutout fidelity so 1-pixel holes stay alpha=0!
                float outAf;
                if (!hasPartialAlpha && !hasCutoutAlpha) {
                    outAf = 1.0f;
                } else {
                    float aw = doWarp ? 0.08f : 0.055f;
                    float aEdgeH = Math.max(Math.abs(a00 - a10), Math.abs(a01 - a11));
                    float aEdgeV = Math.max(Math.abs(a00 - a01), Math.abs(a10 - a11));
                    float atx = aEdgeH > 0.10f ? ToroidalNoise4D.smoothstep(0.5f - aw, 0.5f + aw, fx) : fx;
                    float aty = aEdgeV > 0.10f ? ToroidalNoise4D.smoothstep(0.5f - aw, 0.5f + aw, fy) : fy;
                    outAf = lerp(lerp(a00, a10, atx), lerp(a01, a11, atx), aty);
                    float aEdge = Math.max(aEdgeH, aEdgeV);
                    if (aEdge > 0.25f) {
                        float ab = Math.max(1.0f - Math.abs(atx * 2.0f - 1.0f), 1.0f - Math.abs(aty * 2.0f - 1.0f));
                        boundarySignal = Math.max(boundarySignal, ab * aEdge);
                    }
                }

                outR[idx] = clamp01(outRf);
                outG[idx] = clamp01(outGf);
                outB[idx] = clamp01(outBf);
                if (outEdge != null) {
                    outEdge[idx] = clamp01(boundarySignal);
                }

                if (!hasPartialAlpha && hasCutoutAlpha) {
                    outA[idx] = outAf >= 0.50f ? 255 : 0;
                } else {
                    outA[idx] = Math.max(0, Math.min(255, Math.round(clamp01(outAf) * 255.0f)));
                }
            }
        }
    }

    private static float rgbDist(float r1, float g1, float b1, float r2, float g2, float b2) {
        float dr = r1 - r2;
        float dg = g1 - g2;
        float db = b1 - b2;
        // Balanced RGB perceptual distance (preserves pure hue boundaries like red vs blue book spines!)
        return (float) Math.sqrt(0.45f * dr * dr + 0.55f * dg * dg + 0.38f * db * db);
    }

    private static float lerp(float a, float b, float t) {
        return a + (b - a) * t;
    }

    private static float clamp01(float x) {
        return x < 0.0f ? 0.0f : Math.min(x, 1.0f);
    }
}
