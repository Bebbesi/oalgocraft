package com.latexcraft.v3.client.goo;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.v2.LatexV2Contracts;
import io.netty.buffer.ByteBuf;
import io.netty.buffer.Unpooled;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Locale;
import javax.imageio.ImageIO;
import org.joml.Matrix3f;
import org.joml.Matrix4f;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive JUnit 5 verification for V3 dual-visibility goo coating rendering:
 * <ul>
 *   <li>All 4 goo variants (gloss black, pearlescent white, glowing molten crimson-black, neon
 *       bioluminescent cyan-violet) + intensity/amplifier/extrusion/scroll/pulse math.</li>
 *   <li>Safe reflection fallback when {@code fbxskins} is absent, FBXCraft layer-allowlist
 *       compatibility ({@code Halo}), head-subtree isolation, bone-anchored ribbons, and
 *       singular-bone-safe matrix premultiplication.</li>
 *   <li>Multiplayer {@link GooCoatingSyncPayload} codec round-trip, clamping, {@link GooCoatingSyncCache}
 *       sync/expiry/eviction, and zero client-import dedicated-server safety.</li>
 *   <li>All 18 seamless + LabPBR 1.3 {@code goo_coating_*.png} texture assets on disk.</li>
 * </ul>
 */
final class GooCoatingVisibilityTest {

    private static final Path PROJECT_ROOT = findProjectRoot();

    @AfterEach
    void tearDown() {
        GooCoatingSyncCache.clear();
        FbxGooReflectionBridge.setForceAvailabilityForTest(null);
        FbxGooReflectionBridge.clearCaches();
    }

    // -------------------------------------------------------------------------
    // 1. Variant, color, intensity, extrusion & scroll math
    // -------------------------------------------------------------------------

    @Test
    void variantWireIdsRoundTripAndInvalidIdsFallbackToNone() {
        for (GooCoatingVariant v : GooCoatingVariant.values()) {
            assertEquals(v, GooCoatingVariant.fromId(v.wireId()));
        }
        assertEquals(GooCoatingVariant.NONE, GooCoatingVariant.fromId(-1));
        assertEquals(GooCoatingVariant.NONE, GooCoatingVariant.fromId(99));
        assertEquals(GooCoatingVariant.NONE, GooCoatingVariant.fromId(255));

        assertFalse(GooCoatingVariant.NONE.isVisible());
        assertTrue(GooCoatingVariant.BLACK_GOO.isVisible());
        assertTrue(GooCoatingVariant.WHITE_GOO.isVisible());
        assertTrue(GooCoatingVariant.MOLTEN_LATEX.isVisible());
        assertTrue(GooCoatingVariant.BIOLUMINESCENT.isVisible());

        assertFalse(GooCoatingVariant.BLACK_GOO.isEmissive());
        assertFalse(GooCoatingVariant.WHITE_GOO.isEmissive());
        assertTrue(GooCoatingVariant.MOLTEN_LATEX.isEmissive());
        assertTrue(GooCoatingVariant.BIOLUMINESCENT.isEmissive());
    }

    @Test
    void registryPathClassifierDetectsAllFourGooFamilies() {
        assertEquals(GooCoatingVariant.MOLTEN_LATEX, GooCoatingVariant.classifyRegistryPath("molten_latex_fluid"));
        assertEquals(GooCoatingVariant.MOLTEN_LATEX, GooCoatingVariant.classifyRegistryPath("molten_goo_burn"));
        assertEquals(GooCoatingVariant.BIOLUMINESCENT, GooCoatingVariant.classifyRegistryPath("bioluminescent_sea_anemone"));
        assertEquals(GooCoatingVariant.BIOLUMINESCENT, GooCoatingVariant.classifyRegistryPath("phosphor_goo_coated"));
        assertEquals(GooCoatingVariant.BLACK_GOO, GooCoatingVariant.classifyRegistryPath("goo_coated_black"));
        assertEquals(GooCoatingVariant.BLACK_GOO, GooCoatingVariant.classifyRegistryPath("liquid_goo"));
        assertEquals(GooCoatingVariant.WHITE_GOO, GooCoatingVariant.classifyRegistryPath("goo_coated_white"));
        assertEquals(GooCoatingVariant.WHITE_GOO, GooCoatingVariant.classifyRegistryPath("white_liquid_latex"));
        assertEquals(GooCoatingVariant.NONE, GooCoatingVariant.classifyRegistryPath("vulcanized_stone"));
        assertEquals(GooCoatingVariant.NONE, GooCoatingVariant.classifyRegistryPath(null));
    }

    @Test
    void profileResolutionPrioritySynergiesAndAmplifierScaling() {
        int fullDur = LatexV2Contracts.GOO_COATED_DURATION_TICKS;

        GooCoatingProfile none = GooCoatingProfile.resolve(
                false, 0, 0, false, 0, 0, false, 0, 0, false, 0, 0,
                false, 0, false, false, false, 1.0f);
        assertSame(GooCoatingProfile.NONE, none);
        assertFalse(none.isVisible());
        assertFalse(none.hasShell());
        assertFalse(none.hasEmissivePass());
        assertFalse(none.hasRibbons());

        // Black goo
        GooCoatingProfile black = GooCoatingProfile.resolve(
                true, fullDur, 0, false, 0, 0, false, 0, 0, false, 0, 0,
                false, 0, false, false, false, 2.5f);
        assertEquals(GooCoatingVariant.BLACK_GOO, black.variant());
        assertTrue(black.hasShell());
        assertTrue(black.hasRibbons());
        assertFalse(black.hasEmissivePass());
        assertTrue((black.specularColorArgb() >>> 24) > 120);

        // White goo
        GooCoatingProfile white = GooCoatingProfile.resolve(
                false, 0, 0, true, fullDur, 0, false, 0, 0, false, 0, 0,
                false, 0, false, false, false, 2.5f);
        assertEquals(GooCoatingVariant.WHITE_GOO, white.variant());
        assertTrue(white.hasShell());
        assertTrue(white.hasRibbons());

        // Ignited black goo synergy -> Molten crimson-black latex!
        GooCoatingProfile ignited = GooCoatingProfile.resolve(
                true, fullDur, 1, false, 0, 0, false, 0, 0, false, 0, 0,
                false, 0, false, true, false, 3.0f);
        assertEquals(GooCoatingVariant.MOLTEN_LATEX, ignited.variant());
        assertTrue(ignited.hasEmissivePass());
        assertTrue((ignited.emissiveColorArgb() >>> 24) > 120);

        // Glowing + white goo synergy -> Bioluminescent cyan-violet!
        GooCoatingProfile bioSynergy = GooCoatingProfile.resolve(
                false, 0, 0, true, fullDur, 0, false, 0, 0, false, 0, 0,
                false, 0, false, false, true, 3.0f);
        assertEquals(GooCoatingVariant.BIOLUMINESCENT, bioSynergy.variant());
        assertTrue(bioSynergy.hasEmissivePass());

        // Priority: MOLTEN > BIOLUM > BLACK > WHITE
        GooCoatingProfile allActive = GooCoatingProfile.resolve(
                true, fullDur, 0, true, fullDur, 0, true, fullDur, 2, true, fullDur, 1,
                true, 200, true, false, false, 4.0f);
        assertEquals(GooCoatingVariant.MOLTEN_LATEX, allActive.variant());
        assertEquals(2, allActive.amplifier());
        assertTrue(allActive.rubberscreenSheen());
        assertTrue(allActive.rubberCaged());

        // Amplifier & intensity scaling: higher amp gives thicker FBX extrusion, more ribbons, faster drip cadence
        GooCoatingProfile lowFading = GooCoatingProfile.resolve(
                true, 20, 0, false, 0, 0, false, 0, 0, false, 0, 0,
                false, 0, false, false, false, 1.0f);
        GooCoatingProfile highAmp = GooCoatingProfile.resolve(
                true, fullDur, 3, false, 0, 0, false, 0, 0, false, 0, 0,
                false, 0, false, false, false, 1.0f);
        assertTrue(lowFading.intensity() >= GooCoatingProfile.MIN_ACTIVE_INTENSITY);
        assertTrue(highAmp.intensity() > lowFading.intensity());
        assertTrue(highAmp.fbxExtrusionMeters() > lowFading.fbxExtrusionMeters());
        assertTrue(highAmp.ribbonCount() >= lowFading.ribbonCount());
        assertTrue(highAmp.dripIntervalTicks() <= lowFading.dripIntervalTicks());
    }

    @Test
    void fbxExtrusionProtectsFaceAndScrollPulseMathIsBoundedAndFinite() {
        float bodyExt = GooCoatingProfile.computeFbxExtrusion(GooCoatingVariant.BLACK_GOO, 1.0f, 1, false);
        float headExt = GooCoatingProfile.computeFbxExtrusion(GooCoatingVariant.BLACK_GOO, 1.0f, 1, true);
        assertTrue(bodyExt >= GooCoatingProfile.MIN_FBX_EXTRUSION_M && bodyExt <= GooCoatingProfile.MAX_FBX_EXTRUSION_M);
        assertTrue(headExt > 0.0f && headExt < bodyExt, "Head extrusion must be gentler than body to protect eyes/eyelashes");
        assertEquals(0.0f, GooCoatingProfile.computeFbxExtrusion(GooCoatingVariant.NONE, 1.0f, 0, false));

        // Vertical scroll stays strictly in [0, 1) even on negative or NaN time
        for (float t : new float[]{-12.3f, 0.0f, 0.5f, 17.8f, 9999.4f, Float.NaN, Float.POSITIVE_INFINITY}) {
            float s = GooCoatingProfile.computeVerticalScroll(t, 0.25f);
            assertTrue(Float.isFinite(s) && s >= 0.0f && s < 1.0f, "scroll out of [0,1): " + s);
        }

        // Emissive pulse produces distinct animated colors across time for molten & bioluminescent
        int m0 = GooCoatingProfile.computeEmissivePulseArgb(GooCoatingVariant.MOLTEN_LATEX, 1.0f, 0.0f);
        int m1 = GooCoatingProfile.computeEmissivePulseArgb(GooCoatingVariant.MOLTEN_LATEX, 1.0f, 0.6f);
        assertTrue((m0 >>> 24) > 140 && (m1 >>> 24) > 140);
        assertNotEquals(m0, m1);

        int b0 = GooCoatingProfile.computeEmissivePulseArgb(GooCoatingVariant.BIOLUMINESCENT, 1.0f, 0.0f);
        int b1 = GooCoatingProfile.computeEmissivePulseArgb(GooCoatingVariant.BIOLUMINESCENT, 1.0f, 0.75f);
        assertTrue((b0 >>> 24) > 130 && (b1 >>> 24) > 130);
        assertNotEquals(b0, b1);

        assertEquals(0, GooCoatingProfile.computeEmissivePulseArgb(GooCoatingVariant.BLACK_GOO, 1.0f, 1.0f));
    }

    // -------------------------------------------------------------------------
    // 2. Safe reflection fallback when fbxskins is absent + FBX layer invariants
    // -------------------------------------------------------------------------

    @Test
    void reflectionBridgeDegradesGracefullyWithZeroCrashWhenFbxSkinsAbsent() throws IOException {
        // Static bytecode/source guarantee: FbxGooReflectionBridge never imports dev.fbxskins.* directly
        String bridgeSrc = Files.readString(
                PROJECT_ROOT.resolve(Path.of("src", "main", "java", "com", "latexcraft", "v3", "client", "goo", "FbxGooReflectionBridge.java")),
                StandardCharsets.UTF_8
        );
        assertFalse(bridgeSrc.contains("import dev.fbxskins."),
                "FbxGooReflectionBridge must use pure reflection with ZERO direct dev.fbxskins imports");

        // Headless test environment has no fbxskins loaded; also test forced-unavailable path
        FbxGooReflectionBridge.setForceAvailabilityForTest(false);
        assertFalse(FbxGooReflectionBridge.isAvailable());
        assertFalse(FbxGooReflectionBridge.hasActiveFbxBody(null));
        assertNull(FbxGooReflectionBridge.extractAvatarMesh(null, null));
        assertFalse(FbxGooReflectionBridge.useIrisTrianglePipelines());
        assertFalse(FbxGooReflectionBridge.isIrisShadowPass());
        assertNull(FbxGooReflectionBridge.getIrisTranslucent(GooCoatingTextures.BLACK));
        assertNull(FbxGooReflectionBridge.getIrisEmissive(GooCoatingTextures.MOLTEN_EMISSIVE));
        assertEquals(1.80f, FbxGooReflectionBridge.getAvatarHeight(42, 1.80f), 1e-5f);

        FbxGooReflectionBridge.recordAvatarHeight(42, 1.52f);
        assertEquals(1.52f, FbxGooReflectionBridge.getAvatarHeight(42, 1.80f), 1e-5f);
        FbxGooReflectionBridge.removeAvatarHeight(42);
        assertEquals(1.80f, FbxGooReflectionBridge.getAvatarHeight(42, 1.80f), 1e-5f);
    }

    @Test
    void fbxGooHaloLayerNamePassesFbxSkinsLayerCompatibilityFilter() {
        // Mirrors dev.fbxskins.client.SkinRenderer.isModdedLayerNameCompatible(String) 1:1
        String simple = FbxGooHaloLayer.class.getSimpleName();
        String lower = simple.toLowerCase(Locale.ROOT);
        for (String denied : List.of("armor", "suit", "curio", "glove", "hologram", "swirl",
                "frozen", "freeze", "sunblock", "etfplayer", "potion", "glow")) {
            assertFalse(lower.contains(denied),
                    "FbxGooHaloLayer name must NEVER contain fbxskins denied token: " + denied);
        }
        assertTrue(lower.contains("halo"),
                "FbxGooHaloLayer name must contain 'halo' so fbxskins executes it natively on FBX avatars");
    }

    @Test
    void fbxHeadSubtreeBoneAnchorsAndSingularBonePremultiplyAreSafe() {
        // Build a synthetic 6-bone rig: 0=HIPS, 1=CHEST, 2=NECK, 3=HEAD, 4=FOX_EAR_L(child of HEAD), 5=LEFT_UPPER_ARM(child of CHEST)
        int[] parents = {-1, 0, 1, 2, 3, 1};
        int[] roles = new int[18];
        java.util.Arrays.fill(roles, -1);
        roles[FbxGooReflectionBridge.ROLE_HIPS] = 0;
        roles[FbxGooReflectionBridge.ROLE_CHEST] = 1;
        roles[FbxGooReflectionBridge.ROLE_NECK] = 2;
        roles[FbxGooReflectionBridge.ROLE_HEAD] = 3;
        roles[FbxGooReflectionBridge.ROLE_LEFT_UPPER_ARM] = 5;

        boolean[] headMask = FbxGooReflectionBridge.buildHeadSubtree(parents, roles);
        assertFalse(headMask[0], "HIPS is not head");
        assertFalse(headMask[1], "CHEST is not head");
        assertTrue(headMask[2], "NECK is in head subtree");
        assertTrue(headMask[3], "HEAD is in head subtree");
        assertTrue(headMask[4], "Child ear bone of HEAD must inherit head subtree flag");
        assertFalse(headMask[5], "LEFT_UPPER_ARM is not head");

        // Premultiply 2 bones: bone 0 = valid rotation+translation, bone 1 = singular zero-scale collapsed bone (must NOT NaN!)
        float[] bones = new float[24];
        // Bone 0: identity with translation (0.1, 0.2, 0.3)
        bones[0] = 1f; bones[4] = 1f; bones[8] = 1f;
        bones[9] = 0.1f; bones[10] = 0.2f; bones[11] = 0.3f;
        // Bone 1: all zeros (collapsed hidden bone!)
        float[] posOut = new float[24];
        float[] normOut = new float[18];
        FbxGooHaloLayer.premultiplyBonesSafe(bones, 2, new Matrix4f().identity(), new Matrix3f().identity(), posOut, normOut);
        for (float f : posOut) {
            assertTrue(Float.isFinite(f), "posOut must never contain NaN/Inf");
        }
        for (float f : normOut) {
            assertTrue(Float.isFinite(f), "normOut must never contain NaN/Inf on singular bones");
        }
        assertEquals(0.1f, posOut[9], 1e-5f);
        assertEquals(1.0f, normOut[0], 1e-4f);

        // Verify live bone-anchored ribbon extraction
        float[] pivots = {
                0.0f, 0.75f, 0.0f,
                0.0f, 0.40f, 0.0f,
                0.0f, 0.18f, 0.0f,
                0.0f, 0.05f, 0.0f,
                0.08f, -0.05f, 0.0f,
                0.22f, 0.36f, 0.0f
        };
        float[] identity6 = new float[6 * 12];
        for (int b = 0; b < 6; b++) {
            identity6[b * 12] = 1.0f;
            identity6[b * 12 + 4] = 1.0f;
            identity6[b * 12 + 8] = 1.0f;
        }
        FbxGooReflectionBridge.CachedModelMeta meta = new FbxGooReflectionBridge.CachedModelMeta(
                new float[0], new short[0], new float[0], pivots, roles, 6,
                new int[0], new float[0], new int[0], new float[0],
                List.of(), headMask, 1.55f
        );
        FbxGooReflectionBridge.AvatarMeshSnapshot snap = new FbxGooReflectionBridge.AvatarMeshSnapshot(
                meta, identity6, 0.0f, 0.0f, 0, false, true, false
        );
        float[] anchorsAll = new float[GooDripRibbonRenderer.MAX_ANCHORS * 3];
        int countAll = FbxGooHaloLayer.populateBoneRibbonAnchors(snap, false, 10, anchorsAll);
        int countNoHead = FbxGooHaloLayer.populateBoneRibbonAnchors(snap, true, 10, anchorsAll);
        assertEquals(4, countAll, "CHEST, HIPS, LEFT_UPPER_ARM, HEAD should produce 4 anchors");
        assertEquals(3, countNoHead, "Hiding head in first-person must omit HEAD ribbon anchor");
    }

    // -------------------------------------------------------------------------
    // 3. Multiplayer sync packet codec, cache lifecycle & server side-safety
    // -------------------------------------------------------------------------

    @Test
    void syncPayloadCodecRoundTripClampingAndCacheLifecycle() {
        for (GooCoatingVariant variant : List.of(
                GooCoatingVariant.BLACK_GOO,
                GooCoatingVariant.WHITE_GOO,
                GooCoatingVariant.MOLTEN_LATEX,
                GooCoatingVariant.BIOLUMINESCENT
        )) {
            GooCoatingSyncPayload original = GooCoatingSyncPayload.active(
                    1337 + variant.wireId(),
                    variant,
                    0.82f,
                    2,
                    GooCoatingProfile.FLAG_RUBBERSCREEN | GooCoatingProfile.FLAG_MOLTEN_IMMERSION,
                    640
            );
            assertTrue(original.isActive());

            ByteBuf buf = Unpooled.buffer();
            try {
                GooCoatingSyncPayload.STREAM_CODEC.encode(buf, original);
                GooCoatingSyncPayload decoded = GooCoatingSyncPayload.STREAM_CODEC.decode(buf);
                assertEquals(original, decoded);
                assertEquals(variant, decoded.variant());
                assertEquals(2, decoded.amplifier());
                assertEquals(640, decoded.remainingTicks());
                assertEquals(0.82f, decoded.normalizedIntensity(), 0.01f);

                GooCoatingProfile prof = decoded.toProfile(1.5f);
                assertEquals(variant, prof.variant());
                assertTrue(prof.isVisible());
                assertTrue(prof.rubberscreenSheen());
            } finally {
                buf.release();
            }
        }

        // Malformed / out-of-range wire values with no rubberscreen flag are sanitized to inactive NONE
        GooCoatingSyncPayload sanitizedInactive = new GooCoatingSyncPayload(55, (byte) 99, 999, (byte) 12, (byte) 0xF0, -50);
        assertEquals(GooCoatingVariant.NONE, sanitizedInactive.variant());
        assertEquals(0, sanitizedInactive.intensityByte());
        assertEquals(0, sanitizedInactive.amplifier());
        assertEquals(0, sanitizedInactive.remainingTicks());
        assertFalse(sanitizedInactive.isActive());

        // Malformed wire values WITH rubberscreen flag clamp bounds cleanly and produce a valid sheen profile
        GooCoatingSyncPayload sanitizedScreen = new GooCoatingSyncPayload(56, (byte) 99, 999, (byte) 12, (byte) 0xFF, -50);
        assertEquals(GooCoatingVariant.NONE, sanitizedScreen.variant());
        assertEquals(255, sanitizedScreen.intensityByte());
        assertEquals(4, sanitizedScreen.amplifier());
        assertEquals(0x0F, sanitizedScreen.unsignedFlags());
        assertEquals(0, sanitizedScreen.remainingTicks());
        assertTrue(sanitizedScreen.isActive());
        assertEquals(GooCoatingVariant.BIOLUMINESCENT, sanitizedScreen.toProfile(1.0f).variant());

        // Cache lifecycle: apply -> lookup -> overwrite -> clear -> expiry
        assertTrue(GooCoatingSyncCache.isEmpty());
        GooCoatingSyncPayload pBlack = GooCoatingSyncPayload.active(77, GooCoatingVariant.BLACK_GOO, 0.90f, 1, 0, 500);
        GooCoatingSyncCache.setCurrentTick(100L);
        GooCoatingSyncCache.applySync(pBlack, 100L);
        assertFalse(GooCoatingSyncCache.isEmpty());
        assertTrue(GooCoatingSyncCache.hasActive(77));
        GooCoatingSyncCache.Entry e = GooCoatingSyncCache.get(77, 150L);
        assertNotNull(e);
        assertEquals(GooCoatingVariant.BLACK_GOO, e.variant());

        // Overwrite same entity with Molten Latex
        GooCoatingSyncPayload pMolten = GooCoatingSyncPayload.active(77, GooCoatingVariant.MOLTEN_LATEX, 1.0f, 2, GooCoatingProfile.FLAG_MOLTEN_IMMERSION, 120);
        GooCoatingSyncCache.applySync(pMolten, 150L);
        assertEquals(GooCoatingVariant.MOLTEN_LATEX, GooCoatingSyncCache.get(77, 160L).variant());

        // Stale expiry after STALE_EXPIRY_TICKS
        assertNull(GooCoatingSyncCache.get(77, 150L + GooCoatingSyncCache.STALE_EXPIRY_TICKS + 1L));
        assertTrue(GooCoatingSyncCache.isEmpty());

        // Explicit cleared payload removes entry immediately
        GooCoatingSyncCache.applySync(pMolten, 200L);
        assertEquals(1, GooCoatingSyncCache.size());
        GooCoatingSyncCache.applySync(GooCoatingSyncPayload.cleared(77), 205L);
        assertTrue(GooCoatingSyncCache.isEmpty());
        assertEquals(0, GooCoatingSyncCache.size());

        // Debounce check
        GooCoatingSyncPayload a = GooCoatingSyncPayload.active(10, GooCoatingVariant.WHITE_GOO, 0.80f, 0, 0, 400);
        GooCoatingSyncPayload b = GooCoatingSyncPayload.active(10, GooCoatingVariant.WHITE_GOO, 0.81f, 0, 0, 380);
        GooCoatingSyncPayload c = GooCoatingSyncPayload.active(10, GooCoatingVariant.BIOLUMINESCENT, 0.81f, 0, 0, 380);
        assertTrue(GooCoatingSyncNetwork.payloadsNearlyEqual(a, b));
        assertFalse(GooCoatingSyncNetwork.payloadsNearlyEqual(a, c));
    }

    @Test
    void commonSyncAndMathClassesHaveZeroClientOnlyImports() throws IOException {
        Path gooPkg = PROJECT_ROOT.resolve(Path.of("src", "main", "java", "com", "latexcraft", "v3", "client", "goo"));
        for (String name : List.of(
                "GooCoatingVariant.java",
                "GooCoatingProfile.java",
                "GooCoatingSyncPayload.java",
                "GooCoatingSyncCache.java",
                "GooCoatingSyncNetwork.java"
        )) {
            List<String> lines = Files.readAllLines(gooPkg.resolve(name), StandardCharsets.UTF_8);
            for (String line : lines) {
                String trimmed = line.trim();
                if (trimmed.startsWith("*") || trimmed.startsWith("//") || trimmed.startsWith("/*")) {
                    continue;
                }
                assertFalse(trimmed.contains("net.minecraft.client."),
                        name + " must remain dedicated-server safe with ZERO net.minecraft.client.* code/imports: " + trimmed);
                assertFalse(trimmed.contains("dev.fbxskins."),
                        name + " must contain ZERO dev.fbxskins.* code/imports: " + trimmed);
            }
        }
    }

    // -------------------------------------------------------------------------
    // 4. Texture & LabPBR 1.3 asset integrity
    // -------------------------------------------------------------------------

    @Test
    void allGooCoatingTexturesAndLabPbrMapsExistAndAreValid128PxPngs() throws IOException {
        Path miscDir = PROJECT_ROOT.resolve(Path.of("src", "main", "resources", "assets", "latexcraft", "textures", "misc"));
        List<String> expectedFiles = List.of(
                "goo_coating_black.png",
                "goo_coating_black_n.png",
                "goo_coating_black_s.png",
                "goo_coating_white.png",
                "goo_coating_white_n.png",
                "goo_coating_white_s.png",
                "goo_coating_molten.png",
                "goo_coating_molten_n.png",
                "goo_coating_molten_s.png",
                "goo_coating_molten_emissive.png",
                "goo_coating_bioluminescent.png",
                "goo_coating_bioluminescent_n.png",
                "goo_coating_bioluminescent_s.png",
                "goo_coating_bioluminescent_emissive.png",
                "goo_coating_specular.png",
                "goo_coating_ribbon.png",
                "goo_coating_ribbon_n.png",
                "goo_coating_ribbon_s.png"
        );
        for (String fileName : expectedFiles) {
            Path p = miscDir.resolve(fileName);
            assertTrue(Files.isRegularFile(p), "Missing goo coating texture: " + p);
            BufferedImage img = ImageIO.read(p.toFile());
            assertNotNull(img, "Unreadable PNG: " + fileName);
            assertEquals(128, img.getWidth(), fileName + " width");
            assertEquals(128, img.getHeight(), fileName + " height");
        }
    }

    private static Path findProjectRoot() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cursor != null; i++) {
            if (Files.isRegularFile(cursor.resolve("build.gradle"))
                    && Files.isDirectory(cursor.resolve(Path.of("src", "main", "java")))) {
                return cursor;
            }
            cursor = cursor.getParent();
        }
        throw new IllegalStateException("Could not locate latexcraft module root");
    }
}
