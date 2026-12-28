package com.oalgocraft.neuraltex.math;

import com.oalgocraft.neuraltex.pipeline.TextureMaterialTriple;

/**
 * Pure mathematical 4D-toroidal seamless PBR texture synthesizer (V2 Hyper-Detail Construction).
 *
 * <p>Synthesizes richly constructed, 100% tileable 256x256 Albedo + LabPBR 1.3 Normal/AO/Height ({@code _n})
 * + LabPBR 1.3 Specular/Smoothness/F0/Porosity/SSS/Emissive ({@code _s}) with physically calibrated
 * per-material height ranges so POM &amp; Vulkan Tessellation look razor-sharp and architectural
 * (never over-extruded or pillowy) while revealing fine mineral grains, hairline cracks, mortar sand,
 * chipped brick edges, wood fibers, saw-cut grooves, forged metal plate seams, rivets, and crystal facets.
 */
public final class MathematicalSeamlessEngine {

    private MathematicalSeamlessEngine() {}

    public static TextureMaterialTriple generate(
            String spriteKey,
            int[] srcArgb,
            int srcW,
            int srcH,
            int outW,
            int outH,
            MaterialClassifier.MaterialKind kind) {

        int n = outW * outH;
        float[] baseR = new float[n];
        float[] baseG = new float[n];
        float[] baseB = new float[n];
        int[] baseA = new int[n];

        // 1. Edge-aware periodic Catmull-Rom upsample of source texture (100% seamless!)
        samplePeriodicCatmullRom(srcArgb, srcW, srcH, outW, outH, baseR, baseG, baseB, baseA);

        float[] height = new float[n];
        float[] detailHeight = new float[n]; // High-frequency normal-only micro-detail (keeps POM clean & crisp!)
        float[] albR = new float[n];
        float[] albG = new float[n];
        float[] albB = new float[n];
        float[] smooth = new float[n];
        float[] f0 = new float[n];
        float[] porosityOrSss = new float[n];
        float[] emissive = new float[n];

        String lowerKey = spriteKey != null ? spriteKey.toLowerCase() : "";
        int seed = spriteKey != null ? (spriteKey.hashCode() * 0x45d9f3b) : 0x1337;
        int metalCode = MaterialClassifier.hardcodedMetalF0(spriteKey);
        boolean isOre = lowerKey.contains("_ore") || lowerKey.contains("ancient_debris");
        boolean isGrassTop = lowerKey.contains("grass_block_top");
        boolean isGravel = lowerKey.contains("gravel");
        boolean isLogs = lowerKey.contains("_log") || lowerKey.contains("bark") || lowerKey.contains("_stem");
        boolean isBricks = lowerKey.contains("brick") || lowerKey.contains("tile") || lowerKey.contains("polished_");
        boolean isStoneBricks = lowerKey.contains("stone_brick") || lowerKey.contains("deepslate_brick") || lowerKey.contains("deepslate_tile");
        boolean isSnow = lowerKey.contains("snow");
        boolean isIce = lowerKey.contains("ice");
        boolean isLeaves = lowerKey.contains("leaves");

        // Compute mean source chroma for ore vein mask separation
        float meanR = 0, meanG = 0, meanB = 0;
        for (int i = 0; i < n; i++) {
            meanR += baseR[i];
            meanG += baseG[i];
            meanB += baseB[i];
        }
        float invN = 1.0f / Math.max(1, n);
        meanR *= invN;
        meanG *= invN;
        meanB *= invN;

        float[] w4 = new float[4];
        float[] w4Fine = new float[4];
        float[] b3 = new float[3];
        float bumpScale = bumpScaleFor(kind);

        for (int y = 0; y < outH; y++) {
            float v = (y + 0.5f) / outH;
            int rowOff = y * outW;
            for (int x = 0; x < outW; x++) {
                float u = (x + 0.5f) / outW;
                int idx = rowOff + x;

                float r = baseR[idx];
                float g = baseG[idx];
                float b = baseB[idx];
                float lum = 0.2126f * r + 0.7152f * g + 0.0722f * b;

                float hVal;      // Macro/POM height (calibrated per material so POM is never too strong!)
                float dhMicro;   // Fine constructed micro-relief for sharp normal map detail
                float detailR = 0.0f, detailG = 0.0f, detailB = 0.0f;
                float smVal;
                float f0Val;
                float pSssVal;
                float emVal = 0.0f;

                switch (kind) {
                    case ROCK_STRATIFIED -> {
                        // Constructed geological stone: sedimentary strata + angular cleavage + hairline fissures + mineral crystal speckles + micro-pores!
                        float strata = ToroidalNoise4D.warpedRockTorus(u, v, 3.5f, seed);
                        ToroidalNoise4D.worleyTorus(u, v, 5, 5, 0.88f, seed + 311, w4);
                        ToroidalNoise4D.worleyTorus(u, v, 14, 14, 0.92f, seed + 523, w4Fine);

                        // Sharp hairline fracture cracks
                        float macroCrack = ToroidalNoise4D.smoothstep(0.0f, 0.065f, w4[2]);
                        float microCrack = ToroidalNoise4D.smoothstep(0.0f, 0.09f, w4Fine[2]);
                        float crackMask = macroCrack * (0.65f + 0.35f * microCrack);

                        // Multi-scale mineral grain: medium feldspar + fine quartz/mica grit + micro-pitting
                        float grit = ToroidalNoise4D.fbmTorus(u, v, 24.0f, 24.0f, 3, 2.05f, 0.52f, seed + 617);
                        float pores = ToroidalNoise4D.torusSample(u, v, 64.0f, 64.0f, seed + 787);
                        float mica = ToroidalNoise4D.torusSample(u, v, 54.0f, 54.0f, seed + 911);
                        float pit = pores < 0.14f ? -(0.14f - pores) * 2.2f : 0.0f;
                        float glint = mica > 0.87f ? (mica - 0.87f) * 4.5f : 0.0f;

                        // Balanced stone POM range [0.58 .. 0.96] -> natural rocky relief, zero over-extrusion!
                        float rawH = 0.30f * lum + 0.36f * strata + 0.22f * crackMask + 0.12f * grit;
                        hVal = clamp01(0.58f + 0.38f * rawH - (1.0f - macroCrack) * 0.14f);
                        dhMicro = (grit - 0.5f) * 0.42f + (w4Fine[2] - 0.3f) * 0.28f + pit * 0.55f + (strata - 0.5f) * 0.25f;

                        float shift = (strata - 0.5f) * 0.24f + (grit - 0.5f) * 0.22f
                                - (1.0f - macroCrack) * 0.26f - (1.0f - microCrack) * 0.11f
                                + pit * 0.24f + glint * 0.16f + (w4[3] - 0.5f) * 0.09f;
                        detailR = shift;
                        detailG = shift * 0.98f;
                        detailB = shift * 0.96f;

                        smVal = clamp01(0.14f + 0.18f * strata * crackMask + glint * 0.55f);
                        f0Val = 0.042f + glint * 0.09f;
                        pSssVal = 0.15f * (1.0f - 0.35f * strata);
                    }
                    case COBBLE_MASONRY -> {
                        if (isBricks) {
                            // Constructed architectural masonry: sharp crisp mortar seams with sandy grit,
                            // chipped/spalled brick edges, kiln color variation, surface cracks & stone pitting!
                            int cols = isStoneBricks ? 2 : 4;
                            int rows = isStoneBricks ? 2 : 4;
                            float mortarW = isStoneBricks ? 0.032f : 0.042f;

                            // Slight organic edge chipping on brick joints
                            float chipWarp = (ToroidalNoise4D.fbmTorus(u, v, 20.0f, 20.0f, 2, 2.0f, 0.5f, seed + 29) - 0.5f) * 0.014f;
                            ToroidalNoise4D.brickBondTorus(
                                    ToroidalNoise4D.wrap01(u + chipWarp),
                                    ToroidalNoise4D.wrap01(v + chipWarp),
                                    cols, rows, mortarW, seed + 41, b3);

                            float mortar = b3[1];
                            float bevel = b3[0];
                            float brickId = b3[2];

                            float wear = ToroidalNoise4D.warpedRockTorus(u, v, 6.0f, seed + 173);
                            float grit = ToroidalNoise4D.fbmTorus(u, v, 28.0f, 28.0f, 3, 2.05f, 0.52f, seed + 439);
                            float mortarSand = ToroidalNoise4D.torusSample(u, v, 72.0f, 72.0f, seed + 619);
                            ToroidalNoise4D.worleyTorus(u, v, 10, 10, 0.9f, seed + 751, w4Fine);
                            float brickCrack = ToroidalNoise4D.smoothstep(0.0f, 0.055f, w4Fine[2]);
                            float pores = ToroidalNoise4D.torusSample(u, v, 60.0f, 60.0f, seed + 853);
                            float pit = pores < 0.13f ? -(0.13f - pores) * 2.0f : 0.0f;

                            // Flat-topped architectural bricks [0.76..0.96], cleanly recessed mortar [0.46..0.54] -> ZERO pillowing!
                            float brickH = 0.78f + 0.12f * bevel + 0.05f * wear + 0.03f * lum - (1.0f - brickCrack) * 0.08f;
                            float mortarH = 0.48f + 0.06f * mortarSand;
                            hVal = clamp01(lerp(brickH, mortarH, mortar));
                            dhMicro = lerp(
                                    (grit - 0.5f) * 0.40f + (wear - 0.5f) * 0.25f + pit * 0.50f - (1.0f - brickCrack) * 0.35f,
                                    (mortarSand - 0.5f) * 0.55f,
                                    mortar);

                            float brickShift = (wear - 0.5f) * 0.22f + (grit - 0.5f) * 0.20f
                                    + (brickId - 0.5f) * 0.13f - (1.0f - brickCrack) * 0.20f + pit * 0.22f;
                            float mortarShift = -0.22f + (mortarSand - 0.5f) * 0.18f;
                            float shift = lerp(brickShift, mortarShift, mortar);
                            detailR = shift;
                            detailG = shift * 0.99f;
                            detailB = shift * 0.97f;

                            smVal = clamp01(lerp(0.22f + 0.18f * wear + (grit > 0.78f ? 0.12f : 0.0f), 0.07f, mortar));
                            f0Val = lerp(0.045f, 0.025f, mortar);
                            pSssVal = lerp(0.13f, 0.24f, mortar);
                        } else {
                            // Cobblestone: angular natural quarry stones with crisp mortar crevices + lichen/mineral grain
                            float edgeWarp = (ToroidalNoise4D.fbmTorus(u, v, 14.0f, 14.0f, 2, 2.0f, 0.5f, seed + 17) - 0.5f) * 0.025f;
                            ToroidalNoise4D.worleyTorus(
                                    ToroidalNoise4D.wrap01(u + edgeWarp),
                                    ToroidalNoise4D.wrap01(v + edgeWarp),
                                    5, 5, 0.85f, seed + 71, w4);
                            float joint = ToroidalNoise4D.smoothstep(0.015f, 0.14f, w4[2]);
                            float flatTop = ToroidalNoise4D.smoothstep(0.0f, 0.28f, w4[2]);
                            float rock = ToroidalNoise4D.warpedRockTorus(u, v, 6.0f, seed + 229);
                            float grit = ToroidalNoise4D.fbmTorus(u, v, 28.0f, 28.0f, 3, 2.1f, 0.52f, seed + 509);
                            float sand = ToroidalNoise4D.torusSample(u, v, 68.0f, 68.0f, seed + 887);

                            // Balanced cobblestone relief [0.44 .. 0.96] — flat faceted stone tops, crisp crevices!
                            hVal = clamp01(0.44f + 0.36f * joint * (0.72f + 0.28f * flatTop) + 0.10f * rock + 0.06f * lum);
                            dhMicro = lerp((sand - 0.5f) * 0.45f, (grit - 0.5f) * 0.45f + (rock - 0.5f) * 0.32f, joint);

                            float shift = lerp(-0.26f + (sand - 0.5f) * 0.16f,
                                    (rock - 0.5f) * 0.24f + (grit - 0.5f) * 0.22f + (w4[3] - 0.5f) * 0.16f, joint);
                            detailR = shift;
                            detailG = shift;
                            detailB = shift * 0.98f;

                            smVal = clamp01(0.14f + 0.24f * joint * rock);
                            f0Val = 0.045f;
                            pSssVal = lerp(0.24f, 0.12f, joint);
                        }
                    }
                    case WOOD_GRAIN -> {
                        // Constructed carpentry wood: sharp longitudinal fibers, wood pores, knots,
                        // crisp plank tongue-and-groove bevel seams, and recessed wooden dowel pegs!
                        float warp = ToroidalNoise4D.fbmTorus(u, v, 3.0f, 3.0f, 3, 2.0f, 0.5f, seed + 13) - 0.5f;
                        float knot = ToroidalNoise4D.torusSample(u, v, 3.0f, 3.0f, seed + 199);
                        float knotPull = knot > 0.78f ? (knot - 0.78f) * 0.45f : 0.0f;

                        float fu = isLogs ? 34.0f : 5.0f;
                        float fv = isLogs ? 5.0f : 38.0f;
                        float wu = ToroidalNoise4D.wrap01(u + warp * 0.04f + knotPull);
                        float wv = ToroidalNoise4D.wrap01(v + warp * 0.04f + knotPull);
                        float fiber = ToroidalNoise4D.fbmTorus(wu, wv, fu, fv, 4, 2.05f, 0.54f, seed + 89);
                        float finePore = ToroidalNoise4D.torusSample(wu, wv, isLogs ? 70.0f : 14.0f, isLogs ? 14.0f : 74.0f, seed + 443);
                        float ringWave = (float) (0.5 + 0.5 * Math.sin(
                                (isLogs ? u : v) * ToroidalNoise4D.TAU * 16.0 + warp * 11.0 + knotPull * 24.0));

                        float groove = 1.0f;
                        float nailDip = 0.0f;
                        if (!isLogs) {
                            // 4 crisp horizontal plank seams + staggered vertical butt joints
                            float pv = ToroidalNoise4D.wrap01(v * 4.0f);
                            int plankRow = Math.floorMod((int) Math.floor(v * 4.0f), 4);
                            float pu = ToroidalNoise4D.wrap01(u * 2.0f + ((plankRow & 1) == 1 ? 0.5f : 0.0f));
                            float edgeV = Math.min(pv, 1.0f - pv);
                            float edgeU = Math.min(pu, 1.0f - pu);
                            float hGroove = ToroidalNoise4D.smoothstep(0.010f, 0.045f, edgeV);
                            float vGroove = ToroidalNoise4D.smoothstep(0.008f, 0.028f, edgeU);
                            groove = Math.min(hGroove, vGroove);

                            // Tiny wooden pegs/nails near plank ends
                            float dx1 = pu - 0.08f, dy1 = pv - 0.5f;
                            float dx2 = pu - 0.92f, dy2 = pv - 0.5f;
                            float dNail = Math.min(dx1 * dx1 * 4.0f + dy1 * dy1, dx2 * dx2 * 4.0f + dy2 * dy2);
                            if (dNail < 0.0035f) {
                                nailDip = (1.0f - dNail / 0.0035f) * 0.35f;
                            }
                        } else {
                            // Deep vertical bark fissures on logs
                            float barkRidge = ToroidalNoise4D.ridgedTorus(wu, wv, 14.0f, 3.0f, 4, 2.05f, 0.54f, seed + 307);
                            groove = 0.35f + 0.65f * barkRidge;
                        }

                        // Flat-topped planks [0.74..0.96], shallow crisp grooves [0.52..0.74] -> ZERO ballooning!
                        hVal = clamp01(isLogs
                                ? (0.54f + 0.42f * groove * (0.75f + 0.25f * fiber))
                                : (0.56f + 0.38f * groove + 0.04f * fiber - nailDip * 0.14f));
                        dhMicro = (fiber - 0.5f) * 0.48f + (ringWave - 0.5f) * 0.24f
                                + (finePore < 0.18f ? -0.32f : 0.0f) - nailDip * 0.6f;

                        float shift = (fiber - 0.5f) * 0.24f + (ringWave - 0.5f) * 0.13f
                                + (finePore < 0.18f ? -0.14f : 0.0f)
                                - (1.0f - groove) * 0.28f - nailDip * 0.24f;
                        detailR = shift;
                        detailG = shift * 0.95f;
                        detailB = shift * 0.88f;

                        smVal = clamp01((isLogs ? 0.14f : 0.36f) + 0.18f * fiber * groove - nailDip * 0.2f);
                        f0Val = 0.04f;
                        pSssVal = isLogs ? 0.20f : 0.12f;
                    }
                    case SOIL_ORGANIC -> {
                        // Constructed earth: distinct soil crumbs, micro-pebbles, organic root fibers & lush grass blades
                        ToroidalNoise4D.worleyTorus(u, v, 9, 9, 0.92f, seed + 101, w4);
                        ToroidalNoise4D.worleyTorus(u, v, 18, 18, 0.95f, seed + 223, w4Fine);
                        float clods = ToroidalNoise4D.smoothstep(0.0f, 0.22f, w4[2]);
                        float humus = ToroidalNoise4D.fbmTorus(u, v, 14.0f, 14.0f, 4, 2.05f, 0.54f, seed + 257);
                        float fine = ToroidalNoise4D.fbmTorus(u, v, 36.0f, 36.0f, 3, 2.05f, 0.52f, seed + 401);
                        if (isGrassTop) {
                            float blades1 = ToroidalNoise4D.ridgedTorus(u, v, 20.0f, 12.0f, 3, 2.05f, 0.56f, seed + 733);
                            float blades2 = ToroidalNoise4D.ridgedTorus(u, v, 12.0f, 22.0f, 3, 2.05f, 0.56f, seed + 881);
                            float blades = Math.max(blades1, blades2);
                            hVal = clamp01(0.66f + 0.30f * (0.45f * blades + 0.35f * humus + 0.20f * lum));
                            dhMicro = (blades - 0.5f) * 0.55f + (fine - 0.5f) * 0.32f;
                            float shift = (blades - 0.5f) * 0.26f + (fine - 0.5f) * 0.16f;
                            detailR = shift * 0.92f;
                            detailG = shift * 1.06f;
                            detailB = shift * 0.85f;
                            smVal = clamp01(0.18f + 0.18f * blades);
                            f0Val = 0.035f;
                            pSssVal = 0.38f;
                        } else {
                            float pebble = w4Fine[3] > 0.84f ? ToroidalNoise4D.smoothstep(0.0f, 0.22f, w4Fine[2]) : 0.0f;
                            hVal = clamp01(0.60f + 0.34f * (0.35f * clods + 0.35f * humus + 0.15f * pebble + 0.15f * lum));
                            dhMicro = (fine - 0.5f) * 0.45f + pebble * 0.42f + (clods - 0.5f) * 0.28f;
                            float shift = (humus - 0.5f) * 0.22f + (fine - 0.5f) * 0.18f
                                    - (1.0f - clods) * 0.15f + pebble * 0.18f;
                            detailR = shift;
                            detailG = shift * 0.98f;
                            detailB = shift * 0.95f;
                            smVal = clamp01(0.10f + 0.16f * clods + pebble * 0.22f);
                            f0Val = 0.032f + pebble * 0.02f;
                            pSssVal = 0.24f;
                        }
                    }
                    case SAND_GRAVEL -> {
                        if (isGravel) {
                            ToroidalNoise4D.worleyTorus(u, v, 9, 9, 0.92f, seed + 55, w4);
                            ToroidalNoise4D.worleyTorus(u, v, 17, 17, 0.92f, seed + 193, w4Fine);
                            float p1 = ToroidalNoise4D.smoothstep(0.0f, 0.18f, w4[2]) * clamp01(1.08f - w4[0] * 0.72f);
                            float p2 = ToroidalNoise4D.smoothstep(0.0f, 0.18f, w4Fine[2]) * clamp01(1.05f - w4Fine[0] * 0.75f);
                            float pebble = Math.max(p1, p2 * 0.75f);
                            float grit = ToroidalNoise4D.fbmTorus(u, v, 32.0f, 32.0f, 3, 2.0f, 0.52f, seed + 307);
                            hVal = clamp01(0.50f + 0.46f * pebble);
                            dhMicro = (grit - 0.5f) * 0.42f + (pebble - 0.5f) * 0.40f;
                            float shift = (w4[3] - 0.5f) * 0.22f + (grit - 0.5f) * 0.18f - (1.0f - pebble) * 0.24f;
                            detailR = shift;
                            detailG = shift;
                            detailB = shift;
                            smVal = clamp01(0.14f + 0.28f * pebble);
                            f0Val = 0.045f;
                            pSssVal = 0.22f;
                        } else {
                            // Crisp wind-blown sand micro-ripples + distinct glittering quartz/silica grains
                            float warp = ToroidalNoise4D.fbmTorus(u, v, 3.0f, 3.0f, 3, 2.0f, 0.5f, seed + 7) - 0.5f;
                            float ripple = (float) (0.5 + 0.5 * Math.sin((u * 5.0 + v * 1.0 + warp * 0.65) * ToroidalNoise4D.TAU));
                            float grain = ToroidalNoise4D.fbmTorus(u, v, 42.0f, 42.0f, 3, 2.0f, 0.54f, seed + 613);
                            float glint = ToroidalNoise4D.torusSample(u, v, 76.0f, 76.0f, seed + 823);
                            hVal = clamp01(0.72f + 0.24f * (0.55f * ripple + 0.25f * lum + 0.20f * grain));
                            dhMicro = (grain - 0.5f) * 0.45f + (ripple - 0.5f) * 0.25f;
                            float shift = (ripple - 0.5f) * 0.14f + (grain - 0.5f) * 0.18f + (glint > 0.89f ? 0.14f : 0.0f);
                            detailR = shift;
                            detailG = shift * 0.98f;
                            detailB = shift * 0.94f;
                            smVal = clamp01(0.16f + 0.14f * ripple + (glint > 0.89f ? 0.65f : 0.0f));
                            f0Val = glint > 0.89f ? 0.18f : 0.04f;
                            pSssVal = 0.21f;
                        }
                    }
                    case ICE_SNOW_CRYSTAL -> {
                        ToroidalNoise4D.worleyTorus(u, v, 7, 7, 0.9f, seed + 131, w4);
                        float facet = ToroidalNoise4D.ridgedTorus(u, v, 6.0f, 6.0f, 4, 2.05f, 0.52f, seed + 347);
                        float frost = ToroidalNoise4D.fbmTorus(u, v, 26.0f, 26.0f, 3, 2.05f, 0.52f, seed + 577);
                        float glint = ToroidalNoise4D.torusSample(u, v, 64.0f, 64.0f, seed + 997);
                        // Shallow crisp crystalline relief [0.76..0.98] -> glass/ice stays sleek and reflective!
                        hVal = clamp01(0.76f + 0.22f * (0.35f * facet + 0.35f * w4[2] + 0.30f * lum));
                        dhMicro = (facet - 0.5f) * 0.34f + (frost - 0.5f) * 0.26f;
                        float shift = (facet - 0.5f) * 0.18f + (frost - 0.5f) * 0.13f + (glint > 0.88f ? 0.12f : 0.0f);
                        detailR = shift * 0.95f;
                        detailG = shift;
                        detailB = shift * 1.06f;
                        if (isIce) {
                            smVal = clamp01(0.84f + 0.14f * facet);
                            f0Val = 0.06f;
                            pSssVal = 0.55f;
                        } else if (isSnow) {
                            smVal = clamp01(0.28f + (glint > 0.85f ? 0.62f : 0.16f * frost));
                            f0Val = 0.04f;
                            pSssVal = 0.65f;
                        } else {
                            smVal = clamp01(0.68f + 0.26f * facet);
                            f0Val = 0.14f;
                            pSssVal = 0.42f;
                        }
                    }
                    case METAL_ORE -> {
                        float dr = r - meanR, dg = g - meanG, db = b - meanB;
                        float cdist = (float) Math.sqrt(dr * dr + dg * dg + db * db);
                        float cmax = Math.max(r, Math.max(g, b));
                        float cmin = Math.min(r, Math.min(g, b));
                        float sat = cmax > 1e-4f ? (cmax - cmin) / cmax : 0.0f;
                        float oreMask = isOre ? ToroidalNoise4D.smoothstep(0.10f, 0.22f, cdist + sat * 0.24f) : 1.0f;

                        // Host rock (same hyper-detailed stratified granite!)
                        float strata = ToroidalNoise4D.warpedRockTorus(u, v, 3.8f, seed + 19);
                        ToroidalNoise4D.worleyTorus(u, v, 6, 6, 0.88f, seed + 251, w4);
                        float rockCrack = ToroidalNoise4D.smoothstep(0.0f, 0.07f, w4[2]);
                        float rockGrit = ToroidalNoise4D.fbmTorus(u, v, 26.0f, 26.0f, 3, 2.05f, 0.52f, seed + 617);

                        if (isOre) {
                            // Crisp faceted crystalline ore nuggets embedded in fractured stone sockets!
                            ToroidalNoise4D.worleyTorus(u, v, 14, 14, 0.86f, seed + 701, w4Fine);
                            float crystalFacet = ToroidalNoise4D.ridgedTorus(u, v, 12.0f, 12.0f, 3, 2.0f, 0.5f, seed + 937);
                            float rockH = 0.60f + 0.24f * strata + 0.08f * rockCrack;
                            float oreH = 0.82f + 0.16f * (0.55f * crystalFacet + 0.45f * w4Fine[2]);
                            hVal = clamp01(lerp(rockH, oreH, oreMask));
                            dhMicro = lerp(
                                    (rockGrit - 0.5f) * 0.42f - (1.0f - rockCrack) * 0.35f,
                                    (crystalFacet - 0.5f) * 0.55f + (w4Fine[2] - 0.3f) * 0.35f,
                                    oreMask);
                            float shift = lerp(
                                    (strata - 0.5f) * 0.22f + (rockGrit - 0.5f) * 0.20f - (1.0f - rockCrack) * 0.22f,
                                    (crystalFacet - 0.5f) * 0.26f + 0.08f * w4Fine[2],
                                    oreMask);
                            detailR = shift;
                            detailG = shift;
                            detailB = shift;
                            smVal = clamp01(lerp(0.15f + 0.14f * strata, 0.84f + 0.14f * crystalFacet, oreMask));
                            f0Val = (metalCode >= 230 && oreMask > 0.45f) ? (metalCode / 255.0f) : lerp(0.045f, 0.24f, oreMask);
                            pSssVal = lerp(0.14f, 0.0f, oreMask);
                            if (lowerKey.contains("redstone") && oreMask > 0.45f) {
                                emVal = 0.45f * oreMask;
                            }
                        } else {
                            // Solid forged metal block (iron/gold/copper/netherite):
                            // Sleek beveled metal panel with directional brushed-steel micro-scratches & corner rivets!
                            float edgeU = Math.min(u, 1.0f - u);
                            float edgeV = Math.min(v, 1.0f - v);
                            float border = Math.min(edgeU, edgeV);
                            float panelBevel = ToroidalNoise4D.smoothstep(0.015f, 0.065f, border);
                            float innerGroove = 1.0f - ToroidalNoise4D.smoothstep(0.06f, 0.08f, border)
                                    * (1.0f - ToroidalNoise4D.smoothstep(0.08f, 0.10f, border)) * 0.5f;

                            // Fine directional brushed metal streaks + micro-scratches
                            float brushed = ToroidalNoise4D.fbmTorus(u, v, 42.0f, 6.0f, 3, 2.0f, 0.52f, seed + 419);
                            float scratch = ToroidalNoise4D.ridgedTorus(u, v, 10.0f, 28.0f, 2, 2.0f, 0.5f, seed + 773);
                            float forged = ToroidalNoise4D.fbmTorus(u, v, 12.0f, 12.0f, 3, 2.0f, 0.5f, seed + 547);

                            // 4 corner rivets at (0.14, 0.14), (0.86, 0.14), (0.14, 0.86), (0.86, 0.86)
                            float rx = Math.min(Math.abs(u - 0.13f), Math.abs(u - 0.87f));
                            float ry = Math.min(Math.abs(v - 0.13f), Math.abs(v - 0.87f));
                            float rDist = rx * rx + ry * ry;
                            float rivet = rDist < 0.0014f ? (1.0f - rDist / 0.0014f) : 0.0f;

                            // Sleek shallow architectural metal height [0.84..0.98] -> mirror-clean Bliss sky reflections!
                            hVal = clamp01(0.84f + 0.10f * panelBevel * innerGroove + 0.04f * rivet);
                            dhMicro = (brushed - 0.5f) * 0.22f + (scratch - 0.5f) * 0.14f + (forged - 0.5f) * 0.12f + rivet * 0.45f;

                            float shift = (brushed - 0.5f) * 0.13f + (forged - 0.5f) * 0.09f
                                    - (1.0f - panelBevel) * 0.18f + rivet * 0.14f;
                            detailR = shift;
                            detailG = shift;
                            detailB = shift;

                            smVal = clamp01(0.76f + 0.18f * panelBevel + (brushed - 0.5f) * 0.12f);
                            f0Val = (metalCode >= 230) ? (metalCode / 255.0f) : 0.22f;
                            pSssVal = 0.0f;
                        }
                    }
                    case FOLIAGE_FABRIC -> {
                        if (isLeaves) {
                            ToroidalNoise4D.worleyTorus(u, v, 9, 9, 0.90f, seed + 211, w4);
                            float vein = ToroidalNoise4D.ridgedTorus(u, v, 14.0f, 14.0f, 3, 2.05f, 0.52f, seed + 467);
                            hVal = clamp01(0.68f + 0.28f * (0.45f * w4[2] + 0.35f * vein + 0.20f * lum));
                            dhMicro = (vein - 0.5f) * 0.42f + (w4[2] - 0.3f) * 0.30f;
                            float shift = (vein - 0.5f) * 0.22f + (w4[3] - 0.5f) * 0.13f;
                            detailR = shift * 0.95f;
                            detailG = shift * 1.05f;
                            detailB = shift * 0.90f;
                            smVal = clamp01(0.24f + 0.22f * vein);
                            f0Val = 0.04f;
                            pSssVal = 0.74f;
                        } else {
                            // Crisp woven textile threads (warp & weft) + soft wool fibers
                            float warpT = (float) (0.5 + 0.5 * Math.sin(u * ToroidalNoise4D.TAU * 32.0));
                            float weftT = (float) (0.5 + 0.5 * Math.sin(v * ToroidalNoise4D.TAU * 32.0));
                            float checker = (float) Math.sin(u * ToroidalNoise4D.TAU * 16.0) * (float) Math.sin(v * ToroidalNoise4D.TAU * 16.0);
                            float weave = checker >= 0 ? warpT : weftT;
                            float fuzz = ToroidalNoise4D.fbmTorus(u, v, 30.0f, 30.0f, 3, 2.0f, 0.52f, seed + 601);
                            hVal = clamp01(0.76f + 0.20f * (0.55f * weave + 0.25f * lum + 0.20f * fuzz));
                            dhMicro = (weave - 0.5f) * 0.45f + (fuzz - 0.5f) * 0.28f;
                            float shift = (weave - 0.5f) * 0.19f + (fuzz - 0.5f) * 0.14f;
                            detailR = shift;
                            detailG = shift;
                            detailB = shift;
                            smVal = clamp01(0.08f + 0.10f * weave);
                            f0Val = 0.025f;
                            pSssVal = 0.40f;
                        }
                    }
                    case EMISSIVE_CRYSTAL -> {
                        ToroidalNoise4D.worleyTorus(u, v, 8, 8, 0.88f, seed + 881, w4);
                        float crystal = ToroidalNoise4D.ridgedTorus(u, v, 9.0f, 9.0f, 4, 2.05f, 0.52f, seed + 941);
                        float fine = ToroidalNoise4D.fbmTorus(u, v, 28.0f, 28.0f, 3, 2.0f, 0.5f, seed + 331);
                        hVal = clamp01(0.68f + 0.28f * (0.35f * lum + 0.35f * crystal + 0.30f * w4[2]));
                        dhMicro = (crystal - 0.5f) * 0.45f + (fine - 0.5f) * 0.28f;
                        float shift = (crystal - 0.5f) * 0.22f + (fine - 0.5f) * 0.14f + (w4[2] - 0.2f) * 0.12f;
                        detailR = shift;
                        detailG = shift;
                        detailB = shift;
                        smVal = clamp01(0.62f + 0.28f * crystal);
                        f0Val = 0.14f;
                        pSssVal = 0.35f;
                        emVal = clamp01(0.28f + 0.70f * lum);
                    }
                    default -> {
                        float f = ToroidalNoise4D.fbmTorus(u, v, 14.0f, 14.0f, 4, 2.05f, 0.52f, seed + 3);
                        hVal = clamp01(0.70f + 0.26f * (0.55f * lum + 0.45f * f));
                        dhMicro = (f - 0.5f) * 0.35f;
                        float shift = (f - 0.5f) * 0.18f;
                        detailR = shift;
                        detailG = shift;
                        detailB = shift;
                        smVal = clamp01(0.22f + 0.25f * hVal);
                        f0Val = 0.04f;
                        pSssVal = 0.10f;
                    }
                }

                height[idx] = hVal;
                detailHeight[idx] = clamp01(hVal + dhMicro * 0.22f);
                albR[idx] = clamp01(r + detailR * (0.38f + 0.62f * r));
                albG[idx] = clamp01(g + detailG * (0.38f + 0.62f * g));
                albB[idx] = clamp01(b + detailB * (0.38f + 0.62f * b));
                smooth[idx] = smVal;
                f0[idx] = f0Val;
                porosityOrSss[idx] = pSssVal;
                emissive[idx] = emVal;
            }
        }

        // 2. Compute exact circular analytical LabPBR 1.3 normals from detailHeight (razor-sharp micro-normals!)
        //    while writing calibrated macro height[] into _n.A (balanced POM + Tessellation!)
        int[] albedoArgb = new int[n];
        int[] normalArgb = new int[n];
        int[] specArgb = new int[n];

        for (int y = 0; y < outH; y++) {
            int ym = (y - 1 + outH) % outH;
            int yp = (y + 1) % outH;
            int row = y * outW;
            int rowM = ym * outW;
            int rowP = yp * outW;
            for (int x = 0; x < outW; x++) {
                int xm = (x - 1 + outW) % outW;
                int xp = (x + 1) % outW;
                int idx = row + x;

                float tl = detailHeight[rowM + xm];
                float tc = detailHeight[rowM + x];
                float tr = detailHeight[rowM + xp];
                float ml = detailHeight[row + xm];
                float mc = detailHeight[idx];
                float mr = detailHeight[row + xp];
                float bl = detailHeight[rowP + xm];
                float bc = detailHeight[rowP + x];
                float br = detailHeight[rowP + xp];

                float dhx = ((tr + 2.0f * mr + br) - (tl + 2.0f * ml + bl)) * 0.25f;
                float dhy = ((bl + 2.0f * bc + br) - (tl + 2.0f * tc + tr)) * 0.25f;

                float nx = -dhx * bumpScale;
                float ny = -dhy * bumpScale;
                float nz = 1.0f;
                float invLen = 1.0f / (float) Math.sqrt(nx * nx + ny * ny + nz * nz);
                nx *= invLen;
                ny *= invLen;

                float avgNeighbors = (tl + tc + tr + ml + mr + bl + bc + br) * 0.125f;
                float cavity = clamp01(0.84f + (mc - avgNeighbors) * 4.5f);
                float ao = clamp01(0.32f + 0.68f * cavity * (0.40f + 0.60f * height[idx]));

                float microAo = 0.86f + 0.14f * ao;
                int r8 = toByte(albR[idx] * microAo);
                int g8 = toByte(albG[idx] * microAo);
                int b8 = toByte(albB[idx] * microAo);
                albedoArgb[idx] = (baseA[idx] << 24) | (r8 << 16) | (g8 << 8) | b8;

                int nx8 = toByte(nx * 0.5f + 0.5f);
                int ny8 = toByte(ny * 0.5f + 0.5f);
                int ao8 = toByte(ao);
                int h8 = Math.max(2, toByte(height[idx]));
                normalArgb[idx] = (h8 << 24) | (nx8 << 16) | (ny8 << 8) | ao8;

                int sm8 = toByte(smooth[idx]);
                int f08 = toByte(f0[idx]);
                int ps8 = toByte(porosityOrSss[idx]);
                int em8 = emissive[idx] > 0.02f ? Math.min(254, Math.max(1, toByte(emissive[idx]))) : 255;
                specArgb[idx] = (em8 << 24) | (sm8 << 16) | (f08 << 8) | ps8;
            }
        }

        return new TextureMaterialTriple(
                outW, outH, albedoArgb, normalArgb, specArgb,
                MaterialClassifier.PipelineRoute.MATHEMATICAL_SEAMLESS, kind);
    }

    /** Edge-aware periodic Catmull-Rom RGB upsampling with crisp alpha preservation. */
    public static void samplePeriodicCatmullRom(
            int[] srcArgb, int srcW, int srcH, int outW, int outH,
            float[] outR, float[] outG, float[] outB, int[] outA) {

        float[] sR = new float[srcW * srcH];
        float[] sG = new float[srcW * srcH];
        float[] sB = new float[srcW * srcH];
        int[] sA = new int[srcW * srcH];
        for (int i = 0; i < srcW * srcH; i++) {
            int p = srcArgb[i];
            sA[i] = (p >>> 24) & 0xFF;
            sR[i] = ((p >>> 16) & 0xFF) * (1.0f / 255.0f);
            sG[i] = ((p >>> 8) & 0xFF) * (1.0f / 255.0f);
            sB[i] = (p & 0xFF) * (1.0f / 255.0f);
        }

        float[] hR = new float[srcH * outW];
        float[] hG = new float[srcH * outW];
        float[] hB = new float[srcH * outW];
        int[] x0s = new int[outW], x1s = new int[outW], x2s = new int[outW], x3s = new int[outW];
        float[] wx0 = new float[outW], wx1 = new float[outW], wx2 = new float[outW], wx3 = new float[outW];
        int[] nearestX = new int[outW];

        for (int x = 0; x < outW; x++) {
            float u = (x + 0.5f) / outW;
            float fx = u * srcW - 0.5f;
            int ix = (int) Math.floor(fx);
            float t = fx - ix, t2 = t * t, t3 = t2 * t;
            wx0[x] = -0.5f * t + t2 - 0.5f * t3;
            wx1[x] = 1.0f - 2.5f * t2 + 1.5f * t3;
            wx2[x] = 0.5f * t + 2.0f * t2 - 1.5f * t3;
            wx3[x] = -0.5f * t2 + 0.5f * t3;
            x0s[x] = Math.floorMod(ix - 1, srcW);
            x1s[x] = Math.floorMod(ix, srcW);
            x2s[x] = Math.floorMod(ix + 1, srcW);
            x3s[x] = Math.floorMod(ix + 2, srcW);
            nearestX[x] = Math.floorMod((int) Math.floor(u * srcW), srcW);
        }

        for (int y = 0; y < srcH; y++) {
            int sRow = y * srcW;
            int hRow = y * outW;
            for (int x = 0; x < outW; x++) {
                int i0 = sRow + x0s[x], i1 = sRow + x1s[x], i2 = sRow + x2s[x], i3 = sRow + x3s[x];
                float w0 = wx0[x], w1 = wx1[x], w2 = wx2[x], w3 = wx3[x];
                hR[hRow + x] = sR[i0] * w0 + sR[i1] * w1 + sR[i2] * w2 + sR[i3] * w3;
                hG[hRow + x] = sG[i0] * w0 + sG[i1] * w1 + sG[i2] * w2 + sG[i3] * w3;
                hB[hRow + x] = sB[i0] * w0 + sB[i1] * w1 + sB[i2] * w2 + sB[i3] * w3;
            }
        }

        for (int y = 0; y < outH; y++) {
            float v = (y + 0.5f) / outH;
            float fy = v * srcH - 0.5f;
            int iy = (int) Math.floor(fy);
            float t = fy - iy, t2 = t * t, t3 = t2 * t;
            float w0 = -0.5f * t + t2 - 0.5f * t3;
            float w1 = 1.0f - 2.5f * t2 + 1.5f * t3;
            float w2 = 0.5f * t + 2.0f * t2 - 1.5f * t3;
            float w3 = -0.5f * t2 + 0.5f * t3;
            int r0 = Math.floorMod(iy - 1, srcH) * outW;
            int r1 = Math.floorMod(iy, srcH) * outW;
            int r2 = Math.floorMod(iy + 1, srcH) * outW;
            int r3 = Math.floorMod(iy + 2, srcH) * outW;
            int oRow = y * outW;
            int syNear = Math.floorMod((int) Math.floor(v * srcH), srcH) * srcW;

            for (int x = 0; x < outW; x++) {
                int idx = oRow + x;
                outR[idx] = clamp01(hR[r0 + x] * w0 + hR[r1 + x] * w1 + hR[r2 + x] * w2 + hR[r3 + x] * w3);
                outG[idx] = clamp01(hG[r0 + x] * w0 + hG[r1 + x] * w1 + hG[r2 + x] * w2 + hG[r3 + x] * w3);
                outB[idx] = clamp01(hB[r0 + x] * w0 + hB[r1 + x] * w1 + hB[r2 + x] * w2 + hB[r3 + x] * w3);
                outA[idx] = sA[syNear + nearestX[x]];
            }
        }
    }

    private static float bumpScaleFor(MaterialClassifier.MaterialKind kind) {
        return switch (kind) {
            case COBBLE_MASONRY -> 8.5f;
            case ROCK_STRATIFIED -> 7.8f;
            case METAL_ORE -> 6.8f;
            case WOOD_GRAIN -> 6.5f;
            case SOIL_ORGANIC -> 6.8f;
            case SAND_GRAVEL -> 6.6f;
            case ICE_SNOW_CRYSTAL -> 5.0f;
            case FOLIAGE_FABRIC -> 6.0f;
            case EMISSIVE_CRYSTAL -> 6.2f;
            case NEURAL_RECONSTRUCT -> 6.0f;
        };
    }

    private static float lerp(float a, float b, float t) {
        return a + (b - a) * t;
    }

    private static float clamp01(float x) {
        return x < 0.0f ? 0.0f : Math.min(x, 1.0f);
    }

    private static int toByte(float x) {
        int v = Math.round(clamp01(x) * 255.0f);
        return Math.max(0, Math.min(255, v));
    }
}
