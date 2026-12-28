package com.oalgocraft.neuraltex.pipeline;

import com.oalgocraft.neuraltex.math.MaterialClassifier;

/**
 * Immutable holder for a reconstructed/synthesized texture's full LabPBR 1.3 triple:
 * <ul>
 *   <li>{@code albedoArgb} — ARGB diffuse albedo</li>
 *   <li>{@code normalArgb} — LabPBR 1.3 {@code _n} (R=Nx, G=Ny, B=AO, A=Height)</li>
 *   <li>{@code specularArgb} — LabPBR 1.3 {@code _s} (R=Smoothness, G=F0/Metal, B=Porosity/SSS, A=Emissive)</li>
 * </ul>
 */
public final class TextureMaterialTriple {
    public final int width;
    public final int height;
    public final int[] albedoArgb;
    public final int[] normalArgb;
    public final int[] specularArgb;
    public final MaterialClassifier.PipelineRoute route;
    public final MaterialClassifier.MaterialKind kind;

    public TextureMaterialTriple(
            int width,
            int height,
            int[] albedoArgb,
            int[] normalArgb,
            int[] specularArgb,
            MaterialClassifier.PipelineRoute route,
            MaterialClassifier.MaterialKind kind) {
        this.width = width;
        this.height = height;
        this.albedoArgb = albedoArgb;
        this.normalArgb = normalArgb;
        this.specularArgb = specularArgb;
        this.route = route;
        this.kind = kind;
    }

    /** Downscales this triple by a power-of-two factor (or arbitrary target dimensions) with LabPBR-safe filtering. */
    public TextureMaterialTriple downscaleTo(int targetW, int targetH) {
        if (targetW == width && targetH == height) {
            return this;
        }
        int[] outAlb = boxDownscaleAlbedo(albedoArgb, width, height, targetW, targetH);
        int[] outNorm = boxDownscaleNormal(normalArgb, width, height, targetW, targetH);
        int[] outSpec = boxDownscaleSpecular(specularArgb, width, height, targetW, targetH);
        return new TextureMaterialTriple(targetW, targetH, outAlb, outNorm, outSpec, route, kind);
    }

    /** Upscales (nearest/bilinear) a lower-LOD triple back into a full atlas slot size for dynamic LOD streaming. */
    public TextureMaterialTriple expandToSlot(int slotW, int slotH) {
        if (slotW == width && slotH == height) {
            return this;
        }
        int[] outAlb = bilinearResize(albedoArgb, width, height, slotW, slotH, true);
        int[] outNorm = bilinearResize(normalArgb, width, height, slotW, slotH, false);
        int[] outSpec = nearestResize(specularArgb, width, height, slotW, slotH);
        return new TextureMaterialTriple(slotW, slotH, outAlb, outNorm, outSpec, route, kind);
    }

    private static int[] boxDownscaleAlbedo(int[] src, int sw, int sh, int tw, int th) {
        int[] dst = new int[tw * th];
        for (int y = 0; y < th; y++) {
            int y0 = (y * sh) / th;
            int y1 = Math.max(y0 + 1, ((y + 1) * sh) / th);
            for (int x = 0; x < tw; x++) {
                int x0 = (x * sw) / tw;
                int x1 = Math.max(x0 + 1, ((x + 1) * sw) / tw);
                long sa = 0, sr = 0, sg = 0, sb = 0, count = 0, wsum = 0;
                for (int sy = y0; sy < y1; sy++) {
                    int row = sy * sw;
                    for (int sx = x0; sx < x1; sx++) {
                        int p = src[row + sx];
                        int a = (p >>> 24) & 0xFF;
                        sa += a;
                        if (a > 0) {
                            sr += ((p >>> 16) & 0xFF) * (long) a;
                            sg += ((p >>> 8) & 0xFF) * (long) a;
                            sb += (p & 0xFF) * (long) a;
                            wsum += a;
                        }
                        count++;
                    }
                }
                int oa = (int) (sa / Math.max(1, count));
                int or_, og, ob;
                if (wsum > 0) {
                    or_ = (int) (sr / wsum);
                    og = (int) (sg / wsum);
                    ob = (int) (sb / wsum);
                } else {
                    or_ = og = ob = 0;
                }
                dst[y * tw + x] = (oa << 24) | (or_ << 16) | (og << 8) | ob;
            }
        }
        return dst;
    }

    private static int[] boxDownscaleNormal(int[] src, int sw, int sh, int tw, int th) {
        int[] dst = new int[tw * th];
        for (int y = 0; y < th; y++) {
            int y0 = (y * sh) / th;
            int y1 = Math.max(y0 + 1, ((y + 1) * sh) / th);
            for (int x = 0; x < tw; x++) {
                int x0 = (x * sw) / tw;
                int x1 = Math.max(x0 + 1, ((x + 1) * sw) / tw);
                float nx = 0, ny = 0, nz = 0, ao = 0, h = 0;
                int count = 0;
                for (int sy = y0; sy < y1; sy++) {
                    int row = sy * sw;
                    for (int sx = x0; sx < x1; sx++) {
                        int p = src[row + sx];
                        float xVal = ((p >>> 16) & 0xFF) * (2.0f / 255.0f) - 1.0f;
                        float yVal = ((p >>> 8) & 0xFF) * (2.0f / 255.0f) - 1.0f;
                        float zVal = (float) Math.sqrt(Math.max(0.0f, 1.0f - xVal * xVal - yVal * yVal));
                        nx += xVal;
                        ny += yVal;
                        nz += zVal;
                        ao += (p & 0xFF);
                        h += ((p >>> 24) & 0xFF);
                        count++;
                    }
                }
                float invLen = 1.0f / Math.max(1e-5f, (float) Math.sqrt(nx * nx + ny * ny + nz * nz));
                int nx8 = Math.max(0, Math.min(255, Math.round((nx * invLen * 0.5f + 0.5f) * 255.0f)));
                int ny8 = Math.max(0, Math.min(255, Math.round((ny * invLen * 0.5f + 0.5f) * 255.0f)));
                int ao8 = Math.max(0, Math.min(255, Math.round(ao / Math.max(1, count))));
                int h8 = Math.max(2, Math.min(255, Math.round(h / Math.max(1, count))));
                dst[y * tw + x] = (h8 << 24) | (nx8 << 16) | (ny8 << 8) | ao8;
            }
        }
        return dst;
    }

    /** Discrete-safe LabPBR specular downscale (does not corrupt metallic F0 >= 230 or emissive == 255). */
    private static int[] boxDownscaleSpecular(int[] src, int sw, int sh, int tw, int th) {
        int[] dst = new int[tw * th];
        for (int y = 0; y < th; y++) {
            int y0 = (y * sh) / th;
            int y1 = Math.max(y0 + 1, ((y + 1) * sh) / th);
            for (int x = 0; x < tw; x++) {
                int x0 = (x * sw) / tw;
                int x1 = Math.max(x0 + 1, ((x + 1) * sw) / tw);
                int smSum = 0, f0Sum = 0, psSum = 0, emSum = 0, emCount = 0;
                int metalMax = 0, metalCount = 0;
                int count = 0;
                for (int sy = y0; sy < y1; sy++) {
                    int row = sy * sw;
                    for (int sx = x0; sx < x1; sx++) {
                        int p = src[row + sx];
                        int em = (p >>> 24) & 0xFF;
                        int sm = (p >>> 16) & 0xFF;
                        int g = (p >>> 8) & 0xFF;
                        int ps = p & 0xFF;
                        smSum += sm;
                        if (g >= 230) {
                            metalCount++;
                            metalMax = Math.max(metalMax, g);
                        } else {
                            f0Sum += g;
                        }
                        psSum += ps;
                        if (em < 255) {
                            emSum += em;
                            emCount++;
                        }
                        count++;
                    }
                }
                int sm8 = smSum / Math.max(1, count);
                int g8 = (metalCount * 2 >= count) ? metalMax : (f0Sum / Math.max(1, count - metalCount));
                int ps8 = psSum / Math.max(1, count);
                int em8 = (emCount * 2 >= count && emCount > 0) ? Math.min(254, emSum / emCount) : 255;
                dst[y * tw + x] = (em8 << 24) | (sm8 << 16) | (g8 << 8) | ps8;
            }
        }
        return dst;
    }

    private static int[] bilinearResize(int[] src, int sw, int sh, int tw, int th, boolean preserveCutoutAlpha) {
        int[] dst = new int[tw * th];
        for (int y = 0; y < th; y++) {
            float fy = ((y + 0.5f) / th) * sh - 0.5f;
            int y0 = (int) Math.floor(fy);
            float wy = fy - y0;
            int iy0 = Math.floorMod(y0, sh);
            int iy1 = Math.floorMod(y0 + 1, sh);
            int ny = Math.floorMod((int) Math.floor(((y + 0.5f) / th) * sh), sh);
            for (int x = 0; x < tw; x++) {
                float fx = ((x + 0.5f) / tw) * sw - 0.5f;
                int x0 = (int) Math.floor(fx);
                float wx = fx - x0;
                int ix0 = Math.floorMod(x0, sw);
                int ix1 = Math.floorMod(x0 + 1, sw);
                int nx = Math.floorMod((int) Math.floor(((x + 0.5f) / tw) * sw), sw);

                int p00 = src[iy0 * sw + ix0];
                int p10 = src[iy0 * sw + ix1];
                int p01 = src[iy1 * sw + ix0];
                int p11 = src[iy1 * sw + ix1];

                int r = bilerp((p00 >>> 16) & 0xFF, (p10 >>> 16) & 0xFF, (p01 >>> 16) & 0xFF, (p11 >>> 16) & 0xFF, wx, wy);
                int g = bilerp((p00 >>> 8) & 0xFF, (p10 >>> 8) & 0xFF, (p01 >>> 8) & 0xFF, (p11 >>> 8) & 0xFF, wx, wy);
                int b = bilerp(p00 & 0xFF, p10 & 0xFF, p01 & 0xFF, p11 & 0xFF, wx, wy);
                int a = preserveCutoutAlpha
                        ? ((src[ny * sw + nx] >>> 24) & 0xFF)
                        : bilerp((p00 >>> 24) & 0xFF, (p10 >>> 24) & 0xFF, (p01 >>> 24) & 0xFF, (p11 >>> 24) & 0xFF, wx, wy);
                dst[y * tw + x] = (a << 24) | (r << 16) | (g << 8) | b;
            }
        }
        return dst;
    }

    private static int[] nearestResize(int[] src, int sw, int sh, int tw, int th) {
        int[] dst = new int[tw * th];
        for (int y = 0; y < th; y++) {
            int sy = (y * sh) / th;
            int sRow = sy * sw;
            int dRow = y * tw;
            for (int x = 0; x < tw; x++) {
                int sx = (x * sw) / tw;
                dst[dRow + x] = src[sRow + sx];
            }
        }
        return dst;
    }

    private static int bilerp(int c00, int c10, int c01, int c11, float wx, float wy) {
        float top = c00 + (c10 - c00) * wx;
        float bot = c01 + (c11 - c01) * wx;
        int v = Math.round(top + (bot - top) * wy);
        return Math.max(0, Math.min(255, v));
    }
}
