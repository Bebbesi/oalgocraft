package com.oalgocraft.neuraltex.math;

/**
 * 100% periodic (toroidal-wrapping) Anti-Staircasing (De-Jaggy) + Edge-Directed Subpixel Upsampler.
 *
 * <p>Eliminates pixel stair-stepping ("scalettatura" / jaggies) across ALL Minecraft &amp; modded textures
 * (both internal material edges and alpha/cutout borders) via a 4-stage pipeline:
 * <ol>
 *   <li><b>Separate-Alpha Color Dilation</b> (inspired by TextureUpscaler): fills transparent texels
 *       with nearest opaque RGB over 3 passes so alpha borders never bleed dark fringes into RGB.</li>
 *   <li><b>Multi-Pass 3x3 xBR/EPX Anti-Staircasing Pre-Pass</b> ({@code 16x16 -> 32x32 -> 64x64}):
 *       independently smooths 45-degree and 26.5-degree staircase corners on BOTH the dilated opaque RGB
 *       and the extracted Alpha mask while strictly protecting 90-degree T-junctions, 1-pixel font strokes
 *       (e.g. {@code TNT}), rectangular corners, and isolated 1-pixel holes.</li>
 *   <li><b>Crisp Anti-Aliased Subpixel Reconstruction</b> ({@code 64x64 -> outW x outH}): evaluates smooth
 *       1.5-2px anti-aliased subpixel transitions without soft bilinear blur, with optional toroidal organic
 *       contour warp.</li>
 *   <li><b>Isotropic Smooth Edge-Mask Extraction</b>: computes {@code outEdge} via circular Sobel gradient
 *       on the final anti-aliased RGB + Alpha surface (masked to opaque pixels), guaranteeing silky smooth,
 *       zero-staircase normal and height bevels even along 45-degree diagonals and curves.</li>
 * </ol>
 */
public final class EdgeDirectedUpsampler {

    private EdgeDirectedUpsampler() {}

    /**
     * Reconstructs anti-aliased, de-jagged, 100% tileable RGB + independent de-jagged cutout/translucent
     * alpha + smooth isotropic per-texel material boundary mask {@code outEdge} (in {@code [0..1]}).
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

        // Stage 1: Multi-pass opaque color dilation into transparent border texels (TextureUpscaler pattern)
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

        // Stage 2: Multi-Pass 3x3 xBR/EPX Anti-Staircasing Pre-Pass BEFORE final upscaling!
        // Smooths 45-degree and 26.5-degree pixel staircases on BOTH opaque RGB and independent Alpha mask
        // while preserving 90-degree T-junctions, 1-pixel letters (TNT), and isolated 1-pixel details.
        int curW = srcW;
        int curH = srcH;
        float[] curR = sR;
        float[] curG = sG;
        float[] curB = sB;
        float[] curA = sA;

        // Run 3 anti-staircasing 2x passes (16->32->64->128) on crisp crafted/diagonal textures at 256x,
        // and 2 passes (16->32->64) on smooth natural textures so low-contrast gradients stay silky smooth!
        int maxAaPasses = (outW >= 256 && edgeHalfWidth <= 0.12f) ? 3
                : ((outW >= 128) ? 2 : (outW >= 32 ? 1 : 0));
        for (int pass = 0; pass < maxAaPasses && curW * 2 <= outW && curH * 2 <= outH && curW <= 64; pass++) {
            int nextW = curW * 2;
            int nextH = curH * 2;
            int nextN = nextW * nextH;
            float[] nR = new float[nextN];
            float[] nG = new float[nextN];
            float[] nB = new float[nextN];
            float[] nA = new float[nextN];

            antiStaircase2xRgb(curR, curG, curB, curW, curH, nR, nG, nB, pass == 0);
            if (hasCutoutAlpha || hasPartialAlpha) {
                antiStaircase2xAlpha(curA, curW, curH, nA);
            } else {
                java.util.Arrays.fill(nA, 1.0f);
            }

            curW = nextW;
            curH = nextH;
            curR = nR;
            curG = nG;
            curB = nB;
            curA = nA;
        }

        // Stage 3: Crisp Anti-Aliased Subpixel Reconstruction (curW x curH -> outW x outH)
        // Keeps crisp architectural/crafted edges (~1.5-2px AA at 256x256) while keeping smooth natural
        // materials (stone, snow, sand, terracotta) silky across subtle low-contrast gradients!
        boolean doWarp = warpSrcPx > 1e-4f && outW >= 32;
        float invOutW = 1.0f / outW;
        float invOutH = 1.0f / outH;
        float minW = (edgeHalfWidth <= 0.12f)
                ? Math.max(0.14f, Math.min(0.22f, edgeHalfWidth * 1.55f))
                : Math.max(0.26f, Math.min(0.50f, edgeHalfWidth * 3.40f));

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

                float px = su * curW - 0.5f;
                float py = sv * curH - 0.5f;
                int x0i = (int) Math.floor(px);
                int y0i = (int) Math.floor(py);
                float fx = px - x0i;
                float fy = py - y0i;

                int x0 = Math.floorMod(x0i, curW);
                int x1 = Math.floorMod(x0i + 1, curW);
                int y0 = Math.floorMod(y0i, curH);
                int y1 = Math.floorMod(y0i + 1, curH);

                int i00 = y0 * curW + x0;
                int i10 = y0 * curW + x1;
                int i01 = y1 * curW + x0;
                int i11 = y1 * curW + x1;

                float r00 = curR[i00], g00 = curG[i00], b00 = curB[i00], a00 = curA[i00];
                float r10 = curR[i10], g10 = curG[i10], b10 = curB[i10], a10 = curA[i10];
                float r01 = curR[i01], g01 = curG[i01], b01 = curB[i01], a01 = curA[i01];
                float r11 = curR[i11], g11 = curG[i11], b11 = curB[i11], a11 = curA[i11];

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

                boolean trueDiagMain = maxEdge > 0.10f && dDiagMain < dDiagAnti * 0.62f && dDiagAnti > 0.14f
                        && dTop > 0.08f && dBot > 0.08f && dLeft > 0.08f && dRight > 0.08f;
                boolean trueDiagAnti = maxEdge > 0.10f && dDiagAnti < dDiagMain * 0.62f && dDiagMain > 0.14f
                        && dTop > 0.08f && dBot > 0.08f && dLeft > 0.08f && dRight > 0.08f;

                if (trueDiagMain) {
                    float diagDist = fx - fy;
                    float w = lerp(0.42f, minW * 1.15f, clamp01((dDiagAnti - 0.10f) / 0.24f));
                    float tDiag = clamp01(0.5f * (fx + fy));
                    float dmR = lerp(r00, r11, tDiag);
                    float dmG = lerp(g00, g11, tDiag);
                    float dmB = lerp(b00, b11, tDiag);

                    if (diagDist >= 0.0f) {
                        float s = ToroidalNoise4D.smoothstep(0.5f - w, 0.5f + w, diagDist);
                        outRf = lerp(dmR, r10, s);
                        outGf = lerp(dmG, g10, s);
                        outBf = lerp(dmB, b10, s);
                    } else {
                        float s = ToroidalNoise4D.smoothstep(0.5f - w, 0.5f + w, -diagDist);
                        outRf = lerp(dmR, r01, s);
                        outGf = lerp(dmG, g01, s);
                        outBf = lerp(dmB, b01, s);
                    }
                } else if (trueDiagAnti) {
                    float diagDist = (fx + fy) - 1.0f;
                    float w = lerp(0.42f, minW * 1.15f, clamp01((dDiagMain - 0.10f) / 0.24f));
                    float tDiag = clamp01(0.5f * ((1.0f - fx) + fy));
                    float daR = lerp(r10, r01, tDiag);
                    float daG = lerp(g10, g01, tDiag);
                    float daB = lerp(b10, b01, tDiag);

                    if (diagDist >= 0.0f) {
                        float s = ToroidalNoise4D.smoothstep(0.5f - w, 0.5f + w, diagDist);
                        outRf = lerp(daR, r11, s);
                        outGf = lerp(daG, g11, s);
                        outBf = lerp(daB, b11, s);
                    } else {
                        float s = ToroidalNoise4D.smoothstep(0.5f - w, 0.5f + w, -diagDist);
                        outRf = lerp(daR, r00, s);
                        outGf = lerp(daG, g00, s);
                        outBf = lerp(daB, b00, s);
                    }
                } else {
                    float sharpX = clamp01((edgeH - 0.09f) / 0.22f);
                    float sharpY = clamp01((edgeV - 0.09f) / 0.22f);
                    float wx = lerp(0.50f, minW, sharpX);
                    float wy = lerp(0.50f, minW, sharpY);

                    float tx = sharpX > 0.001f
                            ? lerp(fx, ToroidalNoise4D.smoothstep(0.5f - wx, 0.5f + wx, fx), sharpX)
                            : fx;
                    float ty = sharpY > 0.001f
                            ? lerp(fy, ToroidalNoise4D.smoothstep(0.5f - wy, 0.5f + wy, fy), sharpY)
                            : fy;

                    outRf = lerp(lerp(r00, r10, tx), lerp(r01, r11, tx), ty);
                    outGf = lerp(lerp(g00, g10, tx), lerp(g01, g11, tx), ty);
                    outBf = lerp(lerp(b00, b10, tx), lerp(b01, b11, tx), ty);
                }

                // Independent Anti-Aliased Alpha Mask Reconstruction (de-jagged curved cutouts!)
                float outAf;
                if (!hasPartialAlpha && !hasCutoutAlpha) {
                    outAf = 1.0f;
                } else {
                    float aw = doWarp ? 0.20f : 0.14f;
                    float aEdgeH = Math.max(Math.abs(a00 - a10), Math.abs(a01 - a11));
                    float aEdgeV = Math.max(Math.abs(a00 - a01), Math.abs(a10 - a11));
                    float atx = aEdgeH > 0.10f ? ToroidalNoise4D.smoothstep(0.5f - aw, 0.5f + aw, fx) : fx;
                    float aty = aEdgeV > 0.10f ? ToroidalNoise4D.smoothstep(0.5f - aw, 0.5f + aw, fy) : fy;
                    outAf = lerp(lerp(a00, a10, atx), lerp(a01, a11, atx), aty);
                }

                outR[idx] = clamp01(outRf);
                outG[idx] = clamp01(outGf);
                outB[idx] = clamp01(outBf);

                if (!hasPartialAlpha && hasCutoutAlpha) {
                    outA[idx] = outAf >= 0.50f ? 255 : 0;
                } else {
                    outA[idx] = Math.max(0, Math.min(255, Math.round(clamp01(outAf) * 255.0f)));
                }
            }
        }

        // Stage 4: Smooth Isotropic Edge Mask from the final anti-aliased RGB + Alpha image!
        // Computes rotationally invariant gradient magnitude (zero stair-stepping on 45-degree diagonals
        // and curved cutouts, and strictly zeroed on transparent interiors like glass panes!).
        if (outEdge != null) {
            int rad = Math.max(1, outW / 128); // 2px radius at 256x256, 1px at <=128x128
            for (int y = 0; y < outH; y++) {
                int ym = Math.floorMod(y - rad, outH);
                int yp = Math.floorMod(y + rad, outH);
                int rowM = ym * outW;
                int row0 = y * outW;
                int rowP = yp * outW;
                for (int x = 0; x < outW; x++) {
                    int idx = row0 + x;
                    if (outA[idx] < 128) {
                        outEdge[idx] = 0.0f;
                        continue;
                    }
                    int xm = Math.floorMod(x - rad, outW);
                    int xp = Math.floorMod(x + rad, outW);

                    int iTL = rowM + xm, iTC = rowM + x, iTR = rowM + xp;
                    int iML = row0 + xm,                 iMR = row0 + xp;
                    int iBL = rowP + xm, iBC = rowP + x, iBR = rowP + xp;

                    // Perceptual RGB Sobel gradient (isotropic across horizontal, vertical, and diagonal edges)
                    float gxR = (outR[iTR] + 2.0f * outR[iMR] + outR[iBR]) - (outR[iTL] + 2.0f * outR[iML] + outR[iBL]);
                    float gyR = (outR[iBL] + 2.0f * outR[iBC] + outR[iBR]) - (outR[iTL] + 2.0f * outR[iTC] + outR[iTR]);
                    float gxG = (outG[iTR] + 2.0f * outG[iMR] + outG[iBR]) - (outG[iTL] + 2.0f * outG[iML] + outG[iBL]);
                    float gyG = (outG[iBL] + 2.0f * outG[iBC] + outG[iBR]) - (outG[iTL] + 2.0f * outG[iTC] + outG[iTR]);
                    float gxB = (outB[iTR] + 2.0f * outB[iMR] + outB[iBR]) - (outB[iTL] + 2.0f * outB[iML] + outB[iBL]);
                    float gyB = (outB[iBL] + 2.0f * outB[iBC] + outB[iBR]) - (outB[iTL] + 2.0f * outB[iTC] + outB[iTR]);

                    float gradRgb = (float) Math.sqrt(
                            0.35f * (gxR * gxR + gyR * gyR)
                          + 0.45f * (gxG * gxG + gyG * gyG)
                          + 0.25f * (gxB * gxB + gyB * gyB)) * 0.25f;

                    float edgeSig = ToroidalNoise4D.smoothstep(0.05f, 0.26f, gradRgb);

                    // Also include smooth cutout silhouette boundary for opaque pixels next to transparency
                    if (hasCutoutAlpha || hasPartialAlpha) {
                        float aTL = outA[iTL] * (1.0f / 255.0f), aTC = outA[iTC] * (1.0f / 255.0f), aTR = outA[iTR] * (1.0f / 255.0f);
                        float aML = outA[iML] * (1.0f / 255.0f),                                   aMR = outA[iMR] * (1.0f / 255.0f);
                        float aBL = outA[iBL] * (1.0f / 255.0f), aBC = outA[iBC] * (1.0f / 255.0f), aBR = outA[iBR] * (1.0f / 255.0f);
                        float gxA = (aTR + 2.0f * aMR + aBR) - (aTL + 2.0f * aML + aBL);
                        float gyA = (aBL + 2.0f * aBC + aBR) - (aTL + 2.0f * aTC + aTR);
                        float gradA = (float) Math.sqrt(gxA * gxA + gyA * gyA) * 0.25f;
                        edgeSig = Math.max(edgeSig, ToroidalNoise4D.smoothstep(0.15f, 0.55f, gradA));
                    }

                    outEdge[idx] = clamp01(edgeSig);
                }
            }
        }
    }

    /**
     * Toroidal 3x3 xBR/EPX Continuous Anti-Staircasing 2x pass for RGB.
     *
     * <p>Smooths 45-degree and 26.5-degree diagonal staircases while strictly protecting:
     * <ul>
     *   <li>Straight horizontal/vertical edges and isolated 1-pixel dots ({@code dOrthA} / {@code dOrthB})</li>
     *   <li>90-degree rectangular outer corners ({@code flank1 != E && flank2 != E})</li>
     *   <li>90-degree T-junctions &amp; L-shaped inner corners such as {@code TNT} font serifs
     *       ({@code flank1 ~= S1 && flank2 ~= S2})</li>
     * </ul>
     */
    private static void antiStaircase2xRgb(
            float[] r, float[] g, float[] b, int w, int h,
            float[] outR, float[] outG, float[] outB, boolean protectSerifT) {
        int outW = w * 2;
        for (int y = 0; y < h; y++) {
            int ym = (y - 1 + h) % h;
            int yp = (y + 1) % h;
            int rM = ym * w;
            int r0 = y * w;
            int rP = yp * w;
            int oRow0 = (y * 2) * outW;
            int oRow1 = (y * 2 + 1) * outW;

            for (int x = 0; x < w; x++) {
                int xm = (x - 1 + w) % w;
                int xp = (x + 1) % w;

                int iA = rM + xm, iB = rM + x, iC = rM + xp;
                int iD = r0 + xm, iE = r0 + x, iF = r0 + xp;
                int iG = rP + xm, iH = rP + x, iI = rP + xp;

                float eR = r[iE], eG = g[iE], eB = b[iE];
                float bR = r[iB], bG = g[iB], bB = b[iB];
                float hR = r[iH], hG = g[iH], hB = b[iH];
                float dR = r[iD], dG = g[iD], dB = b[iD];
                float fR = r[iF], fG = g[iF], fB = b[iF];

                float dBH = rgbDist(bR, bG, bB, hR, hG, hB);
                float dDF = rgbDist(dR, dG, dB, fR, fG, fB);

                // Quadrant 00 (top-left): S1=B, S2=D, Opp1=F, Opp2=H, diagCorner=A, flankAlongS1=C (horiz), flankAlongS2=G (vert)
                float wTL = cornerBlendWeight(
                        bR, bG, bB, dR, dG, dB, eR, eG, eB, fR, fG, fB, hR, hG, hB,
                        r[iA], g[iA], b[iA], r[iC], g[iC], b[iC], r[iG], g[iG], b[iG], dBH, dDF, protectSerifT);
                // Quadrant 01 (top-right): S1=B, S2=F, Opp1=D, Opp2=H, diagCorner=C, flankAlongS1=A (horiz), flankAlongS2=I (vert)
                float wTR = cornerBlendWeight(
                        bR, bG, bB, fR, fG, fB, eR, eG, eB, dR, dG, dB, hR, hG, hB,
                        r[iC], g[iC], b[iC], r[iA], g[iA], b[iA], r[iI], g[iI], b[iI], dBH, dDF, protectSerifT);
                // Quadrant 10 (bottom-left): S1=H, S2=D, Opp1=F, Opp2=B, diagCorner=G, flankAlongS1=I (horiz), flankAlongS2=A (vert)
                float wBL = cornerBlendWeight(
                        hR, hG, hB, dR, dG, dB, eR, eG, eB, fR, fG, fB, bR, bG, bB,
                        r[iG], g[iG], b[iG], r[iI], g[iI], b[iI], r[iA], g[iA], b[iA], dBH, dDF, protectSerifT);
                // Quadrant 11 (bottom-right): S1=H, S2=F, Opp1=D, Opp2=B, diagCorner=I, flankAlongS1=G (horiz), flankAlongS2=C (vert)
                float wBR = cornerBlendWeight(
                        hR, hG, hB, fR, fG, fB, eR, eG, eB, dR, dG, dB, bR, bG, bB,
                        r[iI], g[iI], b[iI], r[iG], g[iG], b[iG], r[iC], g[iC], b[iC], dBH, dDF, protectSerifT);

                int ox = x * 2;
                int pTL = oRow0 + ox;
                int pTR = oRow0 + ox + 1;
                int pBL = oRow1 + ox;
                int pBR = oRow1 + ox + 1;

                outR[pTL] = lerp(eR, 0.5f * (bR + dR), wTL);
                outG[pTL] = lerp(eG, 0.5f * (bG + dG), wTL);
                outB[pTL] = lerp(eB, 0.5f * (bB + dB), wTL);

                outR[pTR] = lerp(eR, 0.5f * (bR + fR), wTR);
                outG[pTR] = lerp(eG, 0.5f * (bG + fG), wTR);
                outB[pTR] = lerp(eB, 0.5f * (bB + fB), wTR);

                outR[pBL] = lerp(eR, 0.5f * (hR + dR), wBL);
                outG[pBL] = lerp(eG, 0.5f * (hG + dG), wBL);
                outB[pBL] = lerp(eB, 0.5f * (hB + dB), wBL);

                outR[pBR] = lerp(eR, 0.5f * (hR + fR), wBR);
                outG[pBR] = lerp(eG, 0.5f * (hG + fG), wBR);
                outB[pBR] = lerp(eB, 0.5f * (hB + fB), wBR);
            }
        }
    }

    /**
     * Computes continuous anti-staircasing blend weight in [0..0.95] for a corner bounded by
     * adjacent orthogonal neighbors {@code S1, S2} opposite {@code Opp1, Opp2}.
     */
    private static float cornerBlendWeight(
            float s1R, float s1G, float s1B,
            float s2R, float s2G, float s2B,
            float eR, float eG, float eB,
            float opp1R, float opp1G, float opp1B,
            float opp2R, float opp2G, float opp2B,
            float diagCornerR, float diagCornerG, float diagCornerB,
            float flank1R, float flank1G, float flank1B,
            float flank2R, float flank2G, float flank2B,
            float dOrthA, float dOrthB, boolean protectSerifT) {

        float dS1S2 = rgbDist(s1R, s1G, s1B, s2R, s2G, s2B);
        float dES1 = rgbDist(eR, eG, eB, s1R, s1G, s1B);
        float dES2 = rgbDist(eR, eG, eB, s2R, s2G, s2B);
        float dEAvg = 0.5f * (dES1 + dES2);

        // Straight lines & isolated 1-pixel dots have opposite neighbors equal
        if (dOrthA < 0.08f || dOrthB < 0.08f) {
            return dEAvg < 0.10f ? 0.18f : 0.0f;
        }

        float simS1S2 = 1.0f - ToroidalNoise4D.smoothstep(0.06f, 0.24f, dS1S2);
        float diffE = ToroidalNoise4D.smoothstep(0.05f, 0.20f, Math.min(dES1, dES2));
        float diffOpp = ToroidalNoise4D.smoothstep(0.06f, 0.22f, Math.min(dOrthA, dOrthB));

        if (simS1S2 <= 0.01f || diffE <= 0.01f || diffOpp <= 0.01f) {
            return dEAvg < 0.12f ? 0.16f : 0.0f;
        }

        // Reject true 90-degree inner L/T-junctions (e.g. 'T' in TNT, window corners, brick tee joints):
        // if BOTH S1 continues straight into flank1 (horizontal bar) AND S2 continues straight into flank2 (vertical bar),
        // it is an orthogonal right-angle bar junction, NOT a diagonal staircase!
        float dS1Flank1 = rgbDist(s1R, s1G, s1B, flank1R, flank1G, flank1B);
        float dS2Flank2 = rgbDist(s2R, s2G, s2B, flank2R, flank2G, flank2B);
        if (dS1Flank1 < 0.14f && dS2Flank2 < 0.14f) {
            return 0.0f;
        }
        // On raw source pixel grid (pass 0), protect 1-pixel orthogonal serif endpoints (e.g. 3px-wide 'T' in TNT)
        // where diagCorner == S1/S2 AND one axis continues straight while E is surrounded by background on Opp1 & Opp2!
        if (protectSerifT) {
            float dDiagS = 0.5f * (rgbDist(diagCornerR, diagCornerG, diagCornerB, s1R, s1G, s1B)
                                 + rgbDist(diagCornerR, diagCornerG, diagCornerB, s2R, s2G, s2B));
            float dEOpp1 = rgbDist(eR, eG, eB, opp1R, opp1G, opp1B);
            float dEOpp2 = rgbDist(eR, eG, eB, opp2R, opp2G, opp2B);
            if (dDiagS < 0.14f && (dS1Flank1 < 0.14f || dS2Flank2 < 0.14f) && dEOpp1 < 0.14f && dEOpp2 < 0.14f) {
                return 0.0f;
            }
        }

        // Distinguish a REAL diagonal staircase (at least one flank matches E) from a crisp 90-degree outer corner!
        float dEFlankMin = Math.min(
                rgbDist(eR, eG, eB, flank1R, flank1G, flank1B),
                rgbDist(eR, eG, eB, flank2R, flank2G, flank2B));
        float diagStaircaseMask = 1.0f - ToroidalNoise4D.smoothstep(0.08f, 0.26f, dEFlankMin);
        if (diagStaircaseMask <= 0.01f) {
            return 0.0f;
        }

        float dEDiagCorner = rgbDist(eR, eG, eB, diagCornerR, diagCornerG, diagCornerB);
        float dS1Opp2 = rgbDist(s1R, s1G, s1B, opp2R, opp2G, opp2B);
        float dS2Opp1 = rgbDist(s2R, s2G, s2B, opp1R, opp1G, opp1B);

        float diagSupport = dEDiagCorner + 0.5f * (dS1Opp2 + dS2Opp1);
        float perpSupport = dS1S2 * 2.0f + dEFlankMin * 0.6f;
        float dom = ToroidalNoise4D.smoothstep(-0.08f, 0.25f, diagSupport - perpSupport);

        return clamp01(simS1S2 * diffE * diffOpp * diagStaircaseMask * (0.55f + 0.42f * dom));
    }

    /**
     * Toroidal 3x3 EPX/xBR Anti-Staircasing 2x pass for the independent Alpha mask.
     * Smooths diagonal cutout borders (leaves, flowers, vines, curved arches) while preserving
     * 90-degree rectangular window corners (e.g. doors) and isolated 1-pixel transparent holes!
     */
    private static void antiStaircase2xAlpha(float[] a, int w, int h, float[] outA) {
        int outW = w * 2;
        for (int y = 0; y < h; y++) {
            int ym = (y - 1 + h) % h;
            int yp = (y + 1) % h;
            int rM = ym * w;
            int r0 = y * w;
            int rP = yp * w;
            int oRow0 = (y * 2) * outW;
            int oRow1 = (y * 2 + 1) * outW;

            for (int x = 0; x < w; x++) {
                int xm = (x - 1 + w) % w;
                int xp = (x + 1) % w;

                float aE = a[r0 + x];
                float aA = a[rM + xm], aB = a[rM + x], aC = a[rM + xp];
                float aD = a[r0 + xm],                 aF = a[r0 + xp];
                float aG = a[rP + xm], aH = a[rP + x], aI = a[rP + xp];

                boolean diffBH = Math.abs(aB - aH) > 0.25f;
                boolean diffDF = Math.abs(aD - aF) > 0.25f;

                float tl = aE, tr = aE, bl = aE, br = aE;
                if (diffBH && diffDF) {
                    // Protect 90-degree inner frame corners (e.g. door windows: both bars continue)
                    // while smoothing true 45-degree diagonal cutout borders!
                    if (Math.abs(aB - aD) < 0.25f && Math.abs(aE - aB) > 0.25f
                            && (Math.abs(aE - aC) < 0.25f || Math.abs(aE - aG) < 0.25f)
                            && !(Math.abs(aB - aC) < 0.25f && Math.abs(aD - aG) < 0.25f)) {
                        tl = 0.5f * (aB + aD);
                    }
                    if (Math.abs(aB - aF) < 0.25f && Math.abs(aE - aB) > 0.25f
                            && (Math.abs(aE - aA) < 0.25f || Math.abs(aE - aI) < 0.25f)
                            && !(Math.abs(aB - aA) < 0.25f && Math.abs(aF - aI) < 0.25f)) {
                        tr = 0.5f * (aB + aF);
                    }
                    if (Math.abs(aH - aD) < 0.25f && Math.abs(aE - aH) > 0.25f
                            && (Math.abs(aE - aA) < 0.25f || Math.abs(aE - aI) < 0.25f)
                            && !(Math.abs(aH - aI) < 0.25f && Math.abs(aD - aA) < 0.25f)) {
                        bl = 0.5f * (aH + aD);
                    }
                    if (Math.abs(aH - aF) < 0.25f && Math.abs(aE - aH) > 0.25f
                            && (Math.abs(aE - aC) < 0.25f || Math.abs(aE - aG) < 0.25f)
                            && !(Math.abs(aH - aG) < 0.25f && Math.abs(aF - aC) < 0.25f)) {
                        br = 0.5f * (aH + aF);
                    }
                }

                int ox = x * 2;
                outA[oRow0 + ox] = tl;
                outA[oRow0 + ox + 1] = tr;
                outA[oRow1 + ox] = bl;
                outA[oRow1 + ox + 1] = br;
            }
        }
    }

    private static float rgbDist(float r1, float g1, float b1, float r2, float g2, float b2) {
        float dr = r1 - r2;
        float dg = g1 - g2;
        float db = b1 - b2;
        return (float) Math.sqrt(0.45f * dr * dr + 0.55f * dg * dg + 0.38f * db * db);
    }

    private static float lerp(float a, float b, float t) {
        return a + (b - a) * t;
    }

    private static float clamp01(float x) {
        return x < 0.0f ? 0.0f : Math.min(x, 1.0f);
    }
}
