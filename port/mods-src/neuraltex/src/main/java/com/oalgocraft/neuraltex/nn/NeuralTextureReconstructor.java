package com.oalgocraft.neuraltex.nn;

import com.oalgocraft.neuraltex.math.EdgeDirectedUpsampler;
import com.oalgocraft.neuraltex.math.MaterialClassifier;
import com.oalgocraft.neuraltex.math.MathematicalSeamlessEngine;
import com.oalgocraft.neuraltex.math.ToroidalNoise4D;
import com.oalgocraft.neuraltex.pipeline.TextureMaterialTriple;

/**
 * Pure Java 25 local DLSS5-style Neural Texture Reconstruction (NTR) inference engine.
 *
 * <p>Executes the exact trained {@code NeuralTexReconNet} weights exported by PyTorch on RTX 5090:
 * <ol>
 *   <li>Circular-padded structure encoder {@code (6 -> 24, 2x ResBlock @ 16x16)}</li>
 *   <li>Progressive circular PixelShuffle upsampler {@code (16 -> 32 -> 64, 12-ch latent grid)}</li>
 *   <li>Resolution-independent Periodic Fourier Neural Implicit Material Decoder evaluated at
 *       ANY target resolution {@code (16, 32, 64, 128, 256)} producing photorealistic seamless
 *       Albedo + LabPBR 1.3 {@code _n} (Normal/AO/Height) + LabPBR 1.3 {@code _s} (Smoothness/F0)</li>
 * </ol>
 */
public final class NeuralTextureReconstructor {
    private static final double TAU = Math.PI * 2.0;

    private final NtrWeights weights;
    private final float[] convInW, convInB;
    private final float[] res1C1W, res1C1B, res1C2W, res1C2B;
    private final float[] res2C1W, res2C1B, res2C2W, res2C2B;
    private final float[] up1W, up1B;
    private final float[] up2W, up2B;
    private final float[] mlp1W, mlp1B;
    private final float[] mlp2W, mlp2B;

    public NeuralTextureReconstructor(NtrWeights weights) {
        this.weights = weights;
        this.convInW = weights.require("conv_in.weight").data;
        this.convInB = weights.require("conv_in.bias").data;
        this.res1C1W = weights.require("res1.c1.weight").data;
        this.res1C1B = weights.require("res1.c1.bias").data;
        this.res1C2W = weights.require("res1.c2.weight").data;
        this.res1C2B = weights.require("res1.c2.bias").data;
        this.res2C1W = weights.require("res2.c1.weight").data;
        this.res2C1B = weights.require("res2.c1.bias").data;
        this.res2C2W = weights.require("res2.c2.weight").data;
        this.res2C2B = weights.require("res2.c2.bias").data;
        this.up1W = weights.require("up1.weight").data;
        this.up1B = weights.require("up1.bias").data;
        this.up2W = weights.require("up2.weight").data;
        this.up2B = weights.require("up2.bias").data;
        this.mlp1W = weights.require("mlp1.weight").data;
        this.mlp1B = weights.require("mlp1.bias").data;
        this.mlp2W = weights.require("mlp2.weight").data;
        this.mlp2B = weights.require("mlp2.bias").data;
    }

    public NtrWeights weights() {
        return weights;
    }

    /**
     * Exact float32 raw inference returning (9, outRes, outRes) matching PyTorch {@code NeuralTexReconNet.forward}:
     * channels [0..2]=Albedo RGB, [3]=Nx, [4]=Ny, [5]=AO, [6]=Height, [7]=Smoothness, [8]=F0.
     * Used directly by the numerical parity unit test against {@code ntr_golden.bin}.
     */
    public float[] forwardRaw(float[] rgb16Chw, int inW, int inH, int outRes) {
        // 1. Encode 16x16 -> 64x64 12-ch latent grid
        float[] latent = encodeLatent(rgb16Chw, inW, inH);
        int latW = inW * 4;
        int latH = inH * 4;

        // 2. Periodic Catmull-Rom RGB base matching PyTorch exact float32 math
        float[] baseRgb = periodicCatmullRomChw(rgb16Chw, inW, inH, outRes, outRes);

        // 3. Evaluate Neural Implicit MLP per texel
        int pixels = outRes * outRes;
        float[] out9 = new float[9 * pixels];
        decodeMlpToFloat(latent, latW, latH, baseRgb, outRes, outRes, out9);
        return out9;
    }

    /**
     * Full production neural texture reconstruction returning a ready-to-upload LabPBR 1.3
     * {@link TextureMaterialTriple} at {@code outW x outH} (supports 16, 32, 64, 128, 256).
     */
    public TextureMaterialTriple reconstruct(
            String spriteKey,
            int[] srcArgb,
            int srcW,
            int srcH,
            int outW,
            int outH,
            MaterialClassifier.MaterialKind kind) {

        // Normalize input to 16x16 CHW for the trained toroidal encoder if source is larger/smaller
        int encW = 16;
        int encH = 16;
        float[] rgb16 = extractChwRgb(srcArgb, srcW, srcH, encW, encH);
        float[] latent = encodeLatent(rgb16, encW, encH);

        int seed = spriteKey != null ? (spriteKey.hashCode() * 0x45d9f3b) : 0x51a7;

        // V3 Edge-Directed Sharp Subpixel Base (eliminates Catmull-Rom blur on book spines,
        // crafting table tools, furnace grates, doors, chests, and modded machines!)
        int n = outW * outH;
        float[] baseR = new float[n];
        float[] baseG = new float[n];
        float[] baseB = new float[n];
        int[] baseA = new int[n];
        float[] edgeMask = new float[n];
        EdgeDirectedUpsampler.sampleEdgePreserving(
                srcArgb, srcW, srcH, outW, outH, 0.0f, 0.105f, seed + 17,
                baseR, baseG, baseB, baseA, edgeMask);

        float[] baseChw = new float[3 * n];
        System.arraycopy(baseR, 0, baseChw, 0, n);
        System.arraycopy(baseG, 0, baseChw, n, n);
        System.arraycopy(baseB, 0, baseChw, 2 * n, n);

        // Run exact RTX 5090 trained NeuralTexReconNet implicit decoder over the sharp edge-directed field
        float[] out9 = new float[9 * n];
        decodeMlpToFloat(latent, encW * 4, encH * 4, baseChw, outW, outH, out9);

        int metalCode = MaterialClassifier.hardcodedMetalF0(spriteKey);
        String lowerKey = spriteKey != null ? spriteKey.toLowerCase() : "";
        boolean isLitBlock = lowerKey.contains("_on") || lowerKey.contains("_lit") || lowerKey.contains("active");

        int[] albedoArgb = new int[n];
        int[] normalArgb = new int[n];
        int[] specArgb = new int[n];

        // V5 Precision Chroma-Aware Constructed Micro-Detail + Smooth Isotropic Edge Bevels
        // (ZERO staircase normals, ZERO dark unsharp halos, ZERO phantom transparent artifacts!)
        float[] detailH = new float[n];
        float[] macroH = new float[n];
        float[] colR = new float[n];
        float[] colG = new float[n];
        float[] colB = new float[n];

        for (int y = 0; y < outH; y++) {
            float v = (y + 0.5f) / outH;
            int row = y * outW;
            for (int x = 0; x < outW; x++) {
                float u = (x + 0.5f) / outW;
                int i = row + x;

                float br = baseR[i];
                float bg = baseG[i];
                float bb = baseB[i];
                boolean opaque = baseA[i] >= 128;
                float edge = opaque ? edgeMask[i] : 0.0f;

                // Clamped neural color residual so neural field enhances richness without muddying or darkening edges
                float drNN = clampSigned(out9[i] - br, 0.052f);
                float dgNN = clampSigned(out9[n + i] - bg, 0.052f);
                float dbNN = clampSigned(out9[2 * n + i] - bb, 0.052f);
                float hNN = out9[6 * n + i];
                float lum = 0.2126f * br + 0.7152f * bg + 0.0722f * bb;

                float cmax = Math.max(br, Math.max(bg, bb));
                float cmin = Math.min(br, Math.min(bg, bb));
                float sat = cmax > 1e-4f ? (cmax - cmin) / cmax : 0.0f;

                // Classify pixel material character for constructed micro-detail:
                // 1) Warm wood-like tones -> directional wood grain fibers
                // 2) Low-saturation stone/metal -> brushed forged metal & mineral stone grit
                // 3) Vivid cloth/ceramic/paint -> crisp fine tactile weave/enamel micro-grain
                float woodLikeness = (br > bg * 1.05f && bg > bb * 1.05f && lum > 0.10f && lum < 0.72f)
                        ? ToroidalNoise4D.smoothstep(0.14f, 0.34f, sat) : 0.0f;
                float stoneMetalLikeness = 1.0f - ToroidalNoise4D.smoothstep(0.08f, 0.22f, sat);

                // Attenuate surface grain right on sharp material boundaries so text, bezels, and icons stay razor-sharp
                float flatWeight = opaque ? (1.0f - 0.65f * edge) : 0.0f;
                float woodWarp = (ToroidalNoise4D.fbmTorus(u, v, 4.0f, 4.0f, 2, 2.0f, 0.5f, seed + 13) - 0.5f) * 0.03f;
                float woodFiber = ToroidalNoise4D.fbmTorus(
                        ToroidalNoise4D.wrap01(u + woodWarp), ToroidalNoise4D.wrap01(v + woodWarp),
                        6.0f, 44.0f, 3, 2.05f, 0.54f, seed + 59) - 0.5f;
                float stoneGrit = ToroidalNoise4D.fbmTorus(u, v, 30.0f, 30.0f, 3, 2.05f, 0.54f, seed + 17) - 0.5f;
                float brushedMetal = ToroidalNoise4D.fbmTorus(u, v, 8.0f, 52.0f, 2, 2.0f, 0.50f, seed + 113) - 0.5f;
                float finePore = ToroidalNoise4D.torusSample(u, v, 68.0f, 68.0f, seed + 149);
                float pit = finePore < 0.12f ? -(0.12f - finePore) * 1.35f : 0.0f;

                float constructed = woodLikeness * (woodFiber * 0.24f + stoneGrit * 0.09f + pit * 0.12f)
                        + stoneMetalLikeness * (stoneGrit * 0.22f + brushedMetal * 0.11f + pit * 0.16f)
                        + Math.max(0.0f, 1.0f - woodLikeness - stoneMetalLikeness) * (stoneGrit * 0.14f + woodFiber * 0.06f);
                float grain = constructed * flatWeight;

                // Smooth isotropic architectural crease shading along real material boundaries
                float cleanEdge = ToroidalNoise4D.smoothstep(0.16f, 0.58f, edge);
                float crease = -cleanEdge * 0.065f;
                float colorMod = grain + crease;

                colR[i] = clamp01(br + drNN * 0.38f + colorMod * (0.45f + 0.55f * br));
                colG[i] = clamp01(bg + dgNN * 0.38f + colorMod * (0.45f + 0.55f * bg));
                colB[i] = clamp01(bb + dbNN * 0.38f + colorMod * (0.45f + 0.55f * bb));

                // Architectural calibrated POM height [0.74 .. 0.98] with silky smooth recessed joints
                if (!opaque) {
                    macroH[i] = 0.86f;
                    detailH[i] = 0.86f;
                } else {
                    float calH = clamp01(0.77f + 0.19f * (0.52f * hNN + 0.48f * lum) - cleanEdge * 0.095f);
                    macroH[i] = calH;
                    detailH[i] = clamp01(calH + constructed * 0.58f * flatWeight - cleanEdge * 0.095f);
                }
            }
        }

        for (int y = 0; y < outH; y++) {
            int ym = (y - 1 + outH) % outH;
            int yp = (y + 1) % outH;
            int row = y * outW;
            int rowM = ym * outW;
            int rowP = yp * outW;
            for (int x = 0; x < outW; x++) {
                int xm = (x - 1 + outW) % outW;
                int xp = (x + 1) % outW;
                int i = row + x;

                float dhx = ((detailH[rowM + xp] + 2.0f * detailH[row + xp] + detailH[rowP + xp])
                           - (detailH[rowM + xm] + 2.0f * detailH[row + xm] + detailH[rowP + xm])) * 0.25f;
                float dhy = ((detailH[rowP + xm] + 2.0f * detailH[rowP + x] + detailH[rowP + xp])
                           - (detailH[rowM + xm] + 2.0f * detailH[rowM + x] + detailH[rowM + xp])) * 0.25f;

                float nx = out9[3 * n + i] * 0.35f + (-dhx * 5.6f) * 0.85f;
                float ny = out9[4 * n + i] * 0.35f + (-dhy * 5.6f) * 0.85f;
                float nz = 1.0f;
                float invL = 1.0f / (float) Math.sqrt(nx * nx + ny * ny + nz * nz);
                nx *= invL;
                ny *= invL;

                float ao = clamp01(out9[5 * n + i] * 0.65f + 0.35f - edgeMask[i] * 0.14f);

                // Pixel-level metallic/satin detection (e.g. iron saw on crafting table, brass rivets, steel bezels)
                float cmax = Math.max(colR[i], Math.max(colG[i], colB[i]));
                float cmin = Math.min(colR[i], Math.min(colG[i], colB[i]));
                float sat = cmax > 1e-4f ? (cmax - cmin) / cmax : 0.0f;
                float lum = 0.2126f * colR[i] + 0.7152f * colG[i] + 0.0722f * colB[i];
                float sm = clamp01(out9[7 * n + i] * 0.70f + 0.14f);
                float f0 = out9[8 * n + i];
                if (sat < 0.12f && lum > 0.25f && lum < 0.82f && metalCode >= 230) {
                    sm = Math.max(sm, 0.64f);
                }

                int r8 = toByte(colR[i] * (0.93f + 0.07f * ao));
                int g8 = toByte(colG[i] * (0.93f + 0.07f * ao));
                int b8 = toByte(colB[i] * (0.93f + 0.07f * ao));
                albedoArgb[i] = (baseA[i] << 24) | (r8 << 16) | (g8 << 8) | b8;

                int nx8 = toByte(nx * 0.5f + 0.5f);
                int ny8 = toByte(ny * 0.5f + 0.5f);
                int ao8 = toByte(ao);
                int h8 = Math.max(2, toByte(macroH[i]));
                normalArgb[i] = (h8 << 24) | (nx8 << 16) | (ny8 << 8) | ao8;

                int sm8 = toByte(sm);
                int f08 = (metalCode >= 230 && sm > 0.42f) ? metalCode : Math.min(229, toByte(f0));
                int ps8 = 24;
                int em8 = (isLitBlock && lum > 0.68f && sat > 0.30f) ? Math.min(254, Math.max(40, toByte(lum))) : 255;
                specArgb[i] = (em8 << 24) | (sm8 << 16) | (f08 << 8) | ps8;
            }
        }

        return new TextureMaterialTriple(
                outW, outH, albedoArgb, normalArgb, specArgb,
                MaterialClassifier.PipelineRoute.NEURAL_RECONSTRUCT, kind);
    }

    private static float clampSigned(float x, float maxAbs) {
        return x < -maxAbs ? -maxAbs : Math.min(x, maxAbs);
    }

    private float[] encodeLatent(float[] rgbChw, int w, int h) {
        int hw = w * h;
        float[] feat6 = new float[6 * hw];
        System.arraycopy(rgbChw, 0, feat6, 0, 3 * hw);

        // Luminance circular gradients matching PyTorch circular_grad_features
        float[] lum = new float[hw];
        for (int i = 0; i < hw; i++) {
            lum[i] = 0.2126f * rgbChw[i] + 0.7152f * rgbChw[hw + i] + 0.0722f * rgbChw[2 * hw + i];
        }
        for (int y = 0; y < h; y++) {
            int ym = (y - 1 + h) % h;
            int yp = (y + 1) % h;
            int row = y * w;
            for (int x = 0; x < w; x++) {
                int xm = (x - 1 + w) % w;
                int xp = (x + 1) % w;
                int idx = row + x;
                float gx = 0.5f * (lum[row + xp] - lum[row + xm]);
                float gy = 0.5f * (lum[yp * w + x] - lum[ym * w + x]);
                float gmag = (float) Math.sqrt(gx * gx + gy * gy + 1e-6f);
                feat6[3 * hw + idx] = gmag;
                feat6[4 * hw + idx] = gx;
                feat6[5 * hw + idx] = gy;
            }
        }

        float[] h0 = conv3x3Circular(feat6, 6, w, h, convInW, convInB, 24);
        siluInPlace(h0);

        float[] h1 = resBlock(h0, 24, w, h, res1C1W, res1C1B, res1C2W, res1C2B);
        float[] h2 = resBlock(h1, 24, w, h, res2C1W, res2C1B, res2C2W, res2C2B);

        float[] u1Raw = conv3x3Circular(h2, 24, w, h, up1W, up1B, 64);
        float[] u1 = pixelShuffle2x(u1Raw, 16, w, h);
        siluInPlace(u1);

        float[] u2Raw = conv3x3Circular(u1, 16, w * 2, h * 2, up2W, up2B, 48);
        float[] latent = pixelShuffle2x(u2Raw, 12, w * 2, h * 2);
        siluInPlace(latent);
        return latent;
    }

    private float[] resBlock(float[] x, int ch, int w, int h,
                             float[] w1, float[] b1, float[] w2, float[] b2) {
        float[] mid = conv3x3Circular(x, ch, w, h, w1, b1, ch);
        siluInPlace(mid);
        float[] out = conv3x3Circular(mid, ch, w, h, w2, b2, ch);
        for (int i = 0; i < out.length; i++) {
            float v = x[i] + out[i];
            out[i] = v / (1.0f + (float) Math.exp(-v));
        }
        return out;
    }

    private static float[] conv3x3Circular(float[] in, int inC, int w, int h,
                                           float[] weight, float[] bias, int outC) {
        int hw = w * h;
        float[] out = new float[outC * hw];
        int[] xm = new int[w];
        int[] xp = new int[w];
        for (int x = 0; x < w; x++) {
            xm[x] = (x - 1 + w) % w;
            xp[x] = (x + 1) % w;
        }
        for (int oc = 0; oc < outC; oc++) {
            float b = bias[oc];
            int outBase = oc * hw;
            for (int i = 0; i < hw; i++) {
                out[outBase + i] = b;
            }
            int wOcBase = oc * inC * 9;
            for (int ic = 0; ic < inC; ic++) {
                int inBase = ic * hw;
                int wBase = wOcBase + ic * 9;
                float k00 = weight[wBase],     k01 = weight[wBase + 1], k02 = weight[wBase + 2];
                float k10 = weight[wBase + 3], k11 = weight[wBase + 4], k12 = weight[wBase + 5];
                float k20 = weight[wBase + 6], k21 = weight[wBase + 7], k22 = weight[wBase + 8];

                for (int y = 0; y < h; y++) {
                    int r0 = inBase + ((y - 1 + h) % h) * w;
                    int r1 = inBase + y * w;
                    int r2 = inBase + ((y + 1) % h) * w;
                    int oRow = outBase + y * w;
                    for (int x = 0; x < w; x++) {
                        int xl = xm[x];
                        int xr = xp[x];
                        out[oRow + x] +=
                                in[r0 + xl] * k00 + in[r0 + x] * k01 + in[r0 + xr] * k02
                              + in[r1 + xl] * k10 + in[r1 + x] * k11 + in[r1 + xr] * k12
                              + in[r2 + xl] * k20 + in[r2 + x] * k21 + in[r2 + xr] * k22;
                    }
                }
            }
        }
        return out;
    }

    private static float[] pixelShuffle2x(float[] in, int outC, int w, int h) {
        int outW = w * 2;
        int outH = h * 2;
        int inHw = w * h;
        int outHw = outW * outH;
        float[] out = new float[outC * outHw];
        for (int c = 0; c < outC; c++) {
            int c00 = (c * 4) * inHw;
            int c01 = (c * 4 + 1) * inHw;
            int c10 = (c * 4 + 2) * inHw;
            int c11 = (c * 4 + 3) * inHw;
            int oBase = c * outHw;
            for (int y = 0; y < h; y++) {
                int inRow = y * w;
                int oRow0 = oBase + (y * 2) * outW;
                int oRow1 = oBase + (y * 2 + 1) * outW;
                for (int x = 0; x < w; x++) {
                    int iIdx = inRow + x;
                    int ox = x * 2;
                    out[oRow0 + ox]     = in[c00 + iIdx];
                    out[oRow0 + ox + 1] = in[c01 + iIdx];
                    out[oRow1 + ox]     = in[c10 + iIdx];
                    out[oRow1 + ox + 1] = in[c11 + iIdx];
                }
            }
        }
        return out;
    }

    private void decodeMlpToFloat(float[] latent, int latW, int latH,
                                  float[] baseChw, int outW, int outH, float[] out9) {
        int n = outW * outH;
        int latHw = latW * latH;

        // Precompute X-axis periodic bilinear lookup & trig tables
        int[] lx0 = new int[outW];
        int[] lx1 = new int[outW];
        float[] lwx = new float[outW];
        float[] cos8u = new float[outW];
        float[] sin8u = new float[outW];
        float[] cos32u = new float[outW];
        float[] uArr = new float[outW];

        for (int x = 0; x < outW; x++) {
            float u = (x + 0.5f) / outW;
            uArr[x] = u;
            float fx = u * latW - 0.5f;
            int ix = (int) Math.floor(fx);
            lwx[x] = fx - ix;
            lx0[x] = Math.floorMod(ix, latW);
            lx1[x] = Math.floorMod(ix + 1, latW);
            cos8u[x] = (float) Math.cos(TAU * 8.0 * u);
            sin8u[x] = (float) Math.sin(TAU * 8.0 * u);
            cos32u[x] = (float) Math.cos(TAU * 32.0 * u);
        }

        float[] feat = new float[23];
        float[] hid = new float[24];

        for (int y = 0; y < outH; y++) {
            float v = (y + 0.5f) / outH;
            float fy = v * latH - 0.5f;
            int iy = (int) Math.floor(fy);
            float wy = fy - iy;
            float iwy = 1.0f - wy;
            int ly0 = Math.floorMod(iy, latH) * latW;
            int ly1 = Math.floorMod(iy + 1, latH) * latW;

            float cos8v = (float) Math.cos(TAU * 8.0 * v);
            float sin8v = (float) Math.sin(TAU * 8.0 * v);
            float sin32v = (float) Math.sin(TAU * 32.0 * v);
            int rowOff = y * outW;

            for (int x = 0; x < outW; x++) {
                int idx = rowOff + x;
                float wx = lwx[x];
                float iwx = 1.0f - wx;
                int x0 = lx0[x];
                int x1 = lx1[x];
                int p00 = ly0 + x0;
                int p10 = ly0 + x1;
                int p01 = ly1 + x0;
                int p11 = ly1 + x1;

                // 12-channel bilinear periodic latent features
                for (int c = 0; c < 12; c++) {
                    int cb = c * latHw;
                    float top = latent[cb + p00] * iwx + latent[cb + p10] * wx;
                    float bot = latent[cb + p01] * iwx + latent[cb + p11] * wx;
                    feat[c] = top * iwy + bot * wy;
                }

                // 3-channel bicubic base RGB
                float br = baseChw[idx];
                float bg = baseChw[n + idx];
                float bb = baseChw[2 * n + idx];
                feat[12] = br;
                feat[13] = bg;
                feat[14] = bb;

                // 8-channel periodic torus Fourier features
                float u = uArr[x];
                feat[15] = cos8u[x];
                feat[16] = sin8u[x];
                feat[17] = cos8v;
                feat[18] = sin8v;
                feat[19] = (float) Math.cos(TAU * 16.0 * (u + v));
                feat[20] = (float) Math.sin(TAU * 16.0 * (u - v));
                feat[21] = cos32u[x];
                feat[22] = sin32v;

                // Layer 1: Linear(23 -> 24) + SiLU
                for (int j = 0; j < 24; j++) {
                    int wRow = j * 23;
                    float sum = mlp1B[j];
                    for (int k = 0; k < 23; k++) {
                        sum += mlp1W[wRow + k] * feat[k];
                    }
                    hid[j] = sum / (1.0f + (float) Math.exp(-sum));
                }

                // Layer 2: Linear(24 -> 9) + physical output heads
                for (int o = 0; o < 9; o++) {
                    int wRow = o * 24;
                    float sum = mlp2B[o];
                    for (int j = 0; j < 24; j++) {
                        sum += mlp2W[wRow + j] * hid[j];
                    }
                    float val;
                    if (o == 0) {
                        val = clamp01(br + (float) Math.tanh(sum) * 0.50f);
                    } else if (o == 1) {
                        val = clamp01(bg + (float) Math.tanh(sum) * 0.50f);
                    } else if (o == 2) {
                        val = clamp01(bb + (float) Math.tanh(sum) * 0.50f);
                    } else if (o == 3 || o == 4) {
                        val = (float) Math.tanh(sum);
                    } else {
                        val = sigmoid(sum);
                    }
                    out9[o * n + idx] = val;
                }
            }
        }
    }

    private static float[] periodicCatmullRomChw(float[] rgbChw, int sw, int sh, int tw, int th) {
        int sHw = sw * sh;
        int tHw = tw * th;
        float[] horiz = new float[3 * sh * tw];
        int[] x0 = new int[tw], x1 = new int[tw], x2 = new int[tw], x3 = new int[tw];
        float[] wx0 = new float[tw], wx1 = new float[tw], wx2 = new float[tw], wx3 = new float[tw];
        for (int x = 0; x < tw; x++) {
            float fx = ((x + 0.5f) / tw) * sw - 0.5f;
            int ix = (int) Math.floor(fx);
            float t = fx - ix, t2 = t * t, t3 = t2 * t;
            wx0[x] = -0.5f * t + t2 - 0.5f * t3;
            wx1[x] = 1.0f - 2.5f * t2 + 1.5f * t3;
            wx2[x] = 0.5f * t + 2.0f * t2 - 1.5f * t3;
            wx3[x] = -0.5f * t2 + 0.5f * t3;
            x0[x] = Math.floorMod(ix - 1, sw);
            x1[x] = Math.floorMod(ix, sw);
            x2[x] = Math.floorMod(ix + 1, sw);
            x3[x] = Math.floorMod(ix + 2, sw);
        }
        for (int c = 0; c < 3; c++) {
            int sBase = c * sHw;
            int hBase = c * sh * tw;
            for (int y = 0; y < sh; y++) {
                int sRow = sBase + y * sw;
                int hRow = hBase + y * tw;
                for (int x = 0; x < tw; x++) {
                    horiz[hRow + x] = rgbChw[sRow + x0[x]] * wx0[x]
                            + rgbChw[sRow + x1[x]] * wx1[x]
                            + rgbChw[sRow + x2[x]] * wx2[x]
                            + rgbChw[sRow + x3[x]] * wx3[x];
                }
            }
        }
        float[] out = new float[3 * tHw];
        for (int y = 0; y < th; y++) {
            float fy = ((y + 0.5f) / th) * sh - 0.5f;
            int iy = (int) Math.floor(fy);
            float t = fy - iy, t2 = t * t, t3 = t2 * t;
            float w0 = -0.5f * t + t2 - 0.5f * t3;
            float w1 = 1.0f - 2.5f * t2 + 1.5f * t3;
            float w2 = 0.5f * t + 2.0f * t2 - 1.5f * t3;
            float w3 = -0.5f * t2 + 0.5f * t3;
            int r0 = Math.floorMod(iy - 1, sh) * tw;
            int r1 = Math.floorMod(iy, sh) * tw;
            int r2 = Math.floorMod(iy + 1, sh) * tw;
            int r3 = Math.floorMod(iy + 2, sh) * tw;
            for (int c = 0; c < 3; c++) {
                int hBase = c * sh * tw;
                int oRow = c * tHw + y * tw;
                for (int x = 0; x < tw; x++) {
                    out[oRow + x] = clamp01(
                            horiz[hBase + r0 + x] * w0
                          + horiz[hBase + r1 + x] * w1
                          + horiz[hBase + r2 + x] * w2
                          + horiz[hBase + r3 + x] * w3);
                }
            }
        }
        return out;
    }

    private static float[] extractChwRgb(int[] argb, int sw, int sh, int tw, int th) {
        int hw = tw * th;
        float[] out = new float[3 * hw];
        for (int y = 0; y < th; y++) {
            int y0 = (y * sh) / th;
            int y1 = Math.max(y0 + 1, ((y + 1) * sh) / th);
            for (int x = 0; x < tw; x++) {
                int x0 = (x * sw) / tw;
                int x1 = Math.max(x0 + 1, ((x + 1) * sw) / tw);
                float sr = 0, sg = 0, sb = 0;
                int cnt = 0;
                for (int sy = y0; sy < y1; sy++) {
                    int row = sy * sw;
                    for (int sx = x0; sx < x1; sx++) {
                        int p = argb[row + sx];
                        sr += ((p >>> 16) & 0xFF) * (1.0f / 255.0f);
                        sg += ((p >>> 8) & 0xFF) * (1.0f / 255.0f);
                        sb += (p & 0xFF) * (1.0f / 255.0f);
                        cnt++;
                    }
                }
                int idx = y * tw + x;
                float inv = 1.0f / Math.max(1, cnt);
                out[idx] = sr * inv;
                out[hw + idx] = sg * inv;
                out[2 * hw + idx] = sb * inv;
            }
        }
        return out;
    }

    private static void siluInPlace(float[] arr) {
        for (int i = 0; i < arr.length; i++) {
            float v = arr[i];
            arr[i] = v / (1.0f + (float) Math.exp(-v));
        }
    }

    private static float sigmoid(float x) {
        return 1.0f / (1.0f + (float) Math.exp(-x));
    }

    private static float clamp01(float x) {
        return x < 0.0f ? 0.0f : Math.min(x, 1.0f);
    }

    private static int toByte(float x) {
        int v = Math.round(clamp01(x) * 255.0f);
        return Math.max(0, Math.min(255, v));
    }
}
