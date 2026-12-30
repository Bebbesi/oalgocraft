package com.oalgocraft.client.render;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import net.minecraft.client.resources.metadata.animation.AnimationFrame;
import net.minecraft.client.resources.metadata.animation.AnimationMetadataSection;
import net.minecraft.client.resources.metadata.animation.FrameSize;
import net.minecraft.resources.Identifier;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.MethodNode;

final class RuntimeTextureCapTest {
    private static final class FakeImage implements AutoCloseable {
        final String label;
        final boolean throwOnClose;
        boolean closed;

        FakeImage(String label, boolean throwOnClose) {
            this.label = label;
            this.throwOnClose = throwOnClose;
        }

        @Override
        public void close() {
            closed = true;
            if (throwOnClose) {
                throw new IllegalStateException("simulated native free error");
            }
        }
    }

    @Test
    void propertyParsersHandleDefaultsDisableValuesAndBounds() {
        assertTrue(RuntimeTextureCap.parseBoolean(null, true));
        assertTrue(RuntimeTextureCap.parseBoolean("", true));
        assertTrue(RuntimeTextureCap.parseBoolean("true", false));
        assertTrue(RuntimeTextureCap.parseBoolean("on", false));
        assertTrue(RuntimeTextureCap.parseBoolean("1", false));
        assertFalse(RuntimeTextureCap.parseBoolean("false", true));
        assertFalse(RuntimeTextureCap.parseBoolean("OFF", true));
        assertFalse(RuntimeTextureCap.parseBoolean("0", true));
        assertTrue(RuntimeTextureCap.parseBoolean("bogus", true));

        assertEquals(256, RuntimeTextureCap.parseMaxSize(null, 256, 16));
        assertEquals(256, RuntimeTextureCap.parseMaxSize("  ", 256, 16));
        assertEquals(0, RuntimeTextureCap.parseMaxSize("off", 256, 16));
        assertEquals(0, RuntimeTextureCap.parseMaxSize("false", 256, 16));
        assertEquals(0, RuntimeTextureCap.parseMaxSize("0", 256, 16));
        assertEquals(0, RuntimeTextureCap.parseMaxSize("-128", 256, 16));
        assertEquals(16, RuntimeTextureCap.parseMaxSize("4", 256, 16));
        assertEquals(64, RuntimeTextureCap.parseMaxSize("12", 1024, 64));
        assertEquals(512, RuntimeTextureCap.parseMaxSize("512", 256, 16));
        assertEquals(256, RuntimeTextureCap.parseMaxSize("invalid", 256, 16));

        // blocks.png precedence: explicit maxBlocksAtlasSpriteSize > explicit maxAtlasSpriteSize > 128 default
        assertEquals(128, RuntimeTextureCap.resolveMaxBlocksAtlasSpriteSize(null, null));
        assertEquals(128, RuntimeTextureCap.resolveMaxBlocksAtlasSpriteSize("  ", ""));
        assertEquals(256, RuntimeTextureCap.resolveMaxBlocksAtlasSpriteSize(null, "256"));
        assertEquals(0, RuntimeTextureCap.resolveMaxBlocksAtlasSpriteSize(null, "off"));
        assertEquals(64, RuntimeTextureCap.resolveMaxBlocksAtlasSpriteSize("64", "256"));
        assertEquals(0, RuntimeTextureCap.resolveMaxBlocksAtlasSpriteSize("off", "256"));
        assertEquals(128, RuntimeTextureCap.resolveMaxBlocksAtlasSpriteSize("invalid", "256"));
    }

    @Test
    void atlasPolicyCapsBlocksAt128ItemsAt256CelestialsAt1024AndSkipsGuiAndFonts() {
        Identifier blocks = Identifier.withDefaultNamespace("textures/atlas/blocks.png");
        Identifier items = Identifier.withDefaultNamespace("textures/atlas/items.png");
        Identifier particles = Identifier.withDefaultNamespace("textures/atlas/particles.png");
        Identifier paintings = Identifier.withDefaultNamespace("textures/atlas/paintings.png");
        Identifier chest = Identifier.withDefaultNamespace("textures/atlas/chest.png");
        Identifier celestials = Identifier.withDefaultNamespace("textures/atlas/celestials.png");
        Identifier gui = Identifier.withDefaultNamespace("textures/atlas/gui.png");
        Identifier mapDeco = Identifier.withDefaultNamespace("textures/atlas/map_decorations.png");
        Identifier customGui = Identifier.fromNamespaceAndPath("modid", "textures/atlas/custom_gui.png");
        Identifier customFont = Identifier.fromNamespaceAndPath("modid", "textures/atlas/font_glyphs.png");

        assertEquals(128, RuntimeTextureCap.maxSpriteSizeForAtlas(blocks, true, 128, 256, 1024));
        assertEquals(256, RuntimeTextureCap.maxSpriteSizeForAtlas(items, true, 128, 256, 1024));
        assertEquals(256, RuntimeTextureCap.maxSpriteSizeForAtlas(particles, true, 128, 256, 1024));
        assertEquals(256, RuntimeTextureCap.maxSpriteSizeForAtlas(paintings, true, 128, 256, 1024));
        assertEquals(256, RuntimeTextureCap.maxSpriteSizeForAtlas(chest, true, 128, 256, 1024));
        assertEquals(1024, RuntimeTextureCap.maxSpriteSizeForAtlas(celestials, true, 128, 256, 1024));

        assertEquals(0, RuntimeTextureCap.maxSpriteSizeForAtlas(gui, true, 128, 256, 1024));
        assertEquals(0, RuntimeTextureCap.maxSpriteSizeForAtlas(mapDeco, true, 128, 256, 1024));
        assertEquals(0, RuntimeTextureCap.maxSpriteSizeForAtlas(customGui, true, 128, 256, 1024));
        assertEquals(0, RuntimeTextureCap.maxSpriteSizeForAtlas(customFont, true, 128, 256, 1024));
        assertEquals(0, RuntimeTextureCap.maxSpriteSizeForAtlas(blocks, false, 128, 256, 1024));
        assertEquals(0, RuntimeTextureCap.maxSpriteSizeForAtlas(null, true, 128, 256, 1024));

        assertEquals(4, RuntimeTextureCap.mipAlignmentForAtlas(blocks));
        assertEquals(1, RuntimeTextureCap.mipAlignmentForAtlas(items));
        assertEquals(1, RuntimeTextureCap.mipAlignmentForAtlas(celestials));
    }

    @Test
    void standalonePolicyCapsSkyTitleScopesAndSkipsFontsIconsLogosColormaps() {
        assertTrue(RuntimeTextureCap.shouldCapStandaloneTexture(
                Identifier.fromNamespaceAndPath("macabre", "textures/moon_phasesmacabre.png")));
        assertTrue(RuntimeTextureCap.shouldCapStandaloneTexture(
                Identifier.fromNamespaceAndPath("macabre", "textures/skybox.png")));
        assertTrue(RuntimeTextureCap.shouldCapStandaloneTexture(
                Identifier.fromNamespaceAndPath("macabre", "textures/sunmacabre.png")));
        assertTrue(RuntimeTextureCap.shouldCapStandaloneTexture(
                Identifier.fromNamespaceAndPath("oalgocraft_client", "textures/gui/title/near.png")));
        assertTrue(RuntimeTextureCap.shouldCapStandaloneTexture(
                Identifier.fromNamespaceAndPath("oalgocraft_client", "textures/gui/title/far.png")));
        assertTrue(RuntimeTextureCap.shouldCapStandaloneTexture(
                Identifier.fromNamespaceAndPath("oalgocraft_client", "textures/gui/title/sky.png")));
        assertTrue(RuntimeTextureCap.shouldCapStandaloneTexture(
                Identifier.fromNamespaceAndPath("pointblank", "textures/gui/acogscope.png")));
        assertTrue(RuntimeTextureCap.shouldCapStandaloneTexture(
                Identifier.fromNamespaceAndPath("pointblank", "textures/gui/glow_outline.png")));

        assertFalse(RuntimeTextureCap.shouldCapStandaloneTexture(null));
        assertFalse(RuntimeTextureCap.shouldCapStandaloneTexture(
                Identifier.withDefaultNamespace("textures/font/ascii.png")));
        assertFalse(RuntimeTextureCap.shouldCapStandaloneTexture(
                Identifier.fromNamespaceAndPath("modid", "font/custom_page.png")));
        assertFalse(RuntimeTextureCap.shouldCapStandaloneTexture(
                Identifier.withDefaultNamespace("textures/gui/sprites/hud/heart/full.png")));
        assertFalse(RuntimeTextureCap.shouldCapStandaloneTexture(
                Identifier.withDefaultNamespace("textures/gui/container/inventory.png")));
        assertFalse(RuntimeTextureCap.shouldCapStandaloneTexture(
                Identifier.withDefaultNamespace("textures/gui/icons.png")));
        assertFalse(RuntimeTextureCap.shouldCapStandaloneTexture(
                Identifier.withDefaultNamespace("textures/gui/advancements/window.png")));
        assertFalse(RuntimeTextureCap.shouldCapStandaloneTexture(
                Identifier.withDefaultNamespace("textures/colormap/grass.png")));
        assertFalse(RuntimeTextureCap.shouldCapStandaloneTexture(
                Identifier.withDefaultNamespace("textures/map/map_background.png")));
        assertFalse(RuntimeTextureCap.shouldCapStandaloneTexture(
                Identifier.withDefaultNamespace("textures/mob_effect/speed.png")));
        assertFalse(RuntimeTextureCap.shouldCapStandaloneTexture(
                Identifier.withDefaultNamespace("textures/atlas/blocks.png")));
        assertFalse(RuntimeTextureCap.shouldCapStandaloneTexture(
                Identifier.fromNamespaceAndPath("oalgocraft_client", "textures/gui/title/logo.png")));
        assertFalse(RuntimeTextureCap.shouldCapStandaloneTexture(
                Identifier.withDefaultNamespace("textures/gui/title/minecraft.png")));
    }

    @Test
    void cappedSizesHandleOversizedNonPowerOfTwoAndMipAlignment() {
        assertNull(RuntimeTextureCap.computeCappedFrameSize(16, 16, 256, 4));
        assertNull(RuntimeTextureCap.computeCappedFrameSize(256, 256, 256, 4));
        assertNull(RuntimeTextureCap.computeCappedFrameSize(128, 256, 256, 4));
        assertNull(RuntimeTextureCap.computeCappedFrameSize(2560, 2560, 0, 4));
        assertNull(RuntimeTextureCap.computeCappedFrameSize(0, 2560, 256, 4));

        // Oversized square sprites (including non-PoT dimensions like 2560/1792/1536/1344/896/768)
        for (int dim : new int[] {2560, 1792, 1536, 1344, 1024, 896, 768, 512, 256}) {
            assertArrayEquals(
                    new int[] {128, 128},
                    RuntimeTextureCap.computeCappedFrameSize(dim, dim, 128, 4),
                    "Failed blocks 128px cap for " + dim);
        }
        for (int dim : new int[] {2560, 1792, 1536, 1344, 1024, 896, 768, 512}) {
            assertArrayEquals(
                    new int[] {256, 256},
                    RuntimeTextureCap.computeCappedFrameSize(dim, dim, 256, 4),
                    "Failed square cap for " + dim);
        }

        // Standalone sky/title/moon textures capped to <=1024 preserving aspect ratio
        assertArrayEquals(
                new int[] {1024, 512},
                RuntimeTextureCap.computeCappedFrameSize(8192, 4092, 1024, 1));
        assertArrayEquals(
                new int[] {1024, 683},
                RuntimeTextureCap.computeCappedFrameSize(3072, 2048, 1024, 1));
        assertArrayEquals(
                new int[] {1024, 288},
                RuntimeTextureCap.computeCappedFrameSize(3840, 1080, 1024, 1));
        assertArrayEquals(
                new int[] {1024, 384},
                RuntimeTextureCap.computeCappedFrameSize(2880, 1080, 1024, 1));
        assertArrayEquals(
                new int[] {1024, 1024},
                RuntimeTextureCap.computeCappedFrameSize(2900, 2900, 1024, 1));

        // Non-square blocks.png sprite aligns to multiple of 4 (1024x600 -> 256x150 -> 256x148)
        int[] aligned = RuntimeTextureCap.computeCappedFrameSize(1024, 600, 256, 4);
        assertNotNull(aligned);
        assertEquals(256, aligned[0]);
        assertEquals(0, aligned[1] % 4);
        assertTrue(aligned[1] >= 148 && aligned[1] <= 152);

        // Very thin strip: unaligned atlas keeps 1px minor dimension; blocks mipAlign=4 rounds up to 4px
        assertArrayEquals(
                new int[] {256, 1},
                RuntimeTextureCap.computeCappedFrameSize(512, 2, 256, 1));
        assertArrayEquals(
                new int[] {256, 4},
                RuntimeTextureCap.computeCappedFrameSize(512, 2, 256, 4));
    }

    @Test
    void mipAlignmentFixesNonMultipleOfFourBlocksSpritesWithoutTouchingAlignedOrOtherAtlases() {
        // fastpaintings injects textures/painting/* into blocks.png (e.g. ars_nouveau starbuncle 11x44 = 4x 11x11)
        assertArrayEquals(
                new int[] {12, 12},
                RuntimeTextureCap.computeCappedFrameSize(11, 11, 128, 4));
        // Sub-alignment sprite rounds UP to mipAlign (4) instead of remaining < 4 and breaking mip=2
        assertArrayEquals(
                new int[] {4, 4},
                RuntimeTextureCap.computeCappedFrameSize(3, 3, 128, 4));
        // Already-aligned blocks.png sprite needs no resize
        assertNull(RuntimeTextureCap.computeCappedFrameSize(16, 16, 128, 4));
        // Non-blocks.png atlas (mipAlign == 1) never resizes <= maxSize sprites
        assertNull(RuntimeTextureCap.computeCappedFrameSize(11, 11, 256, 1));

        // Animation metadata for 4-frame 11x11 -> 12x12 painting strip preserves all 4 frames verbatim
        List<AnimationFrame> starbuncleFrames = List.of(
                new AnimationFrame(0, Optional.of(600)),
                new AnimationFrame(1, Optional.of(1)),
                new AnimationFrame(2, Optional.of(1)),
                new AnimationFrame(3, Optional.of(1)));
        AnimationMetadataSection starbuncleMeta =
                new AnimationMetadataSection(Optional.of(starbuncleFrames), Optional.empty(), Optional.empty(), 100, false);
        Optional<AnimationMetadataSection> adjusted = RuntimeTextureCap.adjustAnimationMetadata(
                Optional.of(starbuncleMeta), new FrameSize(11, 11), new FrameSize(12, 12));
        assertSame(starbuncleMeta, adjusted.orElseThrow());
        assertEquals(Optional.of(starbuncleFrames), adjusted.orElseThrow().frames());
    }

    @Test
    void adjustAnimationMetadataPreservesFramesAndUpdatesDimensions() {
        assertTrue(RuntimeTextureCap.adjustAnimationMetadata(
                Optional.empty(), new FrameSize(512, 512), new FrameSize(256, 256)).isEmpty());

        List<AnimationFrame> frames = List.of(
                new AnimationFrame(0, Optional.of(3)),
                new AnimationFrame(2, Optional.of(5)));
        AnimationMetadataSection squareNoExplicit =
                new AnimationMetadataSection(Optional.of(frames), Optional.empty(), Optional.empty(), 2, true);
        Optional<AnimationMetadataSection> unchanged = RuntimeTextureCap.adjustAnimationMetadata(
                Optional.of(squareNoExplicit), new FrameSize(512, 512), new FrameSize(256, 256));
        assertSame(squareNoExplicit, unchanged.orElseThrow());

        AnimationMetadataSection explicitDims =
                new AnimationMetadataSection(Optional.of(frames), Optional.of(512), Optional.of(512), 4, true);
        AnimationMetadataSection scaledExplicit = RuntimeTextureCap.adjustAnimationMetadata(
                Optional.of(explicitDims), new FrameSize(512, 512), new FrameSize(256, 256)).orElseThrow();
        assertEquals(Optional.of(256), scaledExplicit.frameWidth());
        assertEquals(Optional.of(256), scaledExplicit.frameHeight());
        assertEquals(Optional.of(frames), scaledExplicit.frames());
        assertEquals(4, scaledExplicit.defaultFrameTime());
        assertTrue(scaledExplicit.interpolatedFrames());

        AnimationMetadataSection nonSquare =
                new AnimationMetadataSection(Optional.empty(), Optional.empty(), Optional.empty(), 1, false);
        AnimationMetadataSection scaledNonSquare = RuntimeTextureCap.adjustAnimationMetadata(
                Optional.of(nonSquare), new FrameSize(512, 256), new FrameSize(256, 128)).orElseThrow();
        assertEquals(Optional.of(256), scaledNonSquare.frameWidth());
        assertEquals(Optional.of(128), scaledNonSquare.frameHeight());
        assertEquals(1, scaledNonSquare.defaultFrameTime());
        assertFalse(scaledNonSquare.interpolatedFrames());
    }

    @Test
    void pbrDetectionMatchesNormalAndSpecularSuffixesOnly() {
        assertTrue(RuntimeTextureCap.isPbrDataTexture(
                Identifier.fromNamespaceAndPath("latexcraft", "block/rubber_n")));
        assertTrue(RuntimeTextureCap.isPbrDataTexture(
                Identifier.fromNamespaceAndPath("latexcraft", "textures/block/rubber_n.png")));
        assertTrue(RuntimeTextureCap.isPbrDataTexture(
                Identifier.fromNamespaceAndPath("latexcraft", "block/rubber_s")));
        assertTrue(RuntimeTextureCap.isPbrDataTexture(
                Identifier.fromNamespaceAndPath("latexcraft", "textures/block/rubber_s.png")));
        assertFalse(RuntimeTextureCap.isPbrDataTexture(null));

        assertFalse(RuntimeTextureCap.isPbrDataTexture(
                Identifier.fromNamespaceAndPath("latexcraft", "block/rubber")));
        assertFalse(RuntimeTextureCap.isPbrDataTexture(
                Identifier.fromNamespaceAndPath("modid", "textures/block/iron_block.png")));
    }

    @Test
    void alphaBoxDownscaleAvoidsBlackFringesAndPreservesSolidColor() {
        // 2x2 block: 1 opaque red pixel + 3 transparent BLACK pixels -> must stay pure red (no black fringe)
        int opaqueRed = (0xFF << 24) | 0x0000FF; // ABGR: R=255, G=0, B=0, A=255
        int transparentBlack = 0x00000000;
        int[] src = {
            opaqueRed, transparentBlack,
            transparentBlack, transparentBlack
        };
        int[] dst = RuntimeTextureCap.downscalePixelsAlphaBox(src, 2, 2, 1, 1);
        assertEquals(1, dst.length);
        int r = dst[0] & 0xFF;
        int g = (dst[0] >>> 8) & 0xFF;
        int b = (dst[0] >>> 16) & 0xFF;
        int a = (dst[0] >>> 24) & 0xFF;
        assertEquals(255, r, "Opaque RGB must not be darkened by transparent black neighbors");
        assertEquals(0, g);
        assertEquals(0, b);
        assertEquals(64, a); // (255 + 2) / 4 = 64

        // Fully transparent block preserves unweighted average cleanly without division by zero
        int[] zeroAlpha = {0x00102030, 0x00102030, 0x00102030, 0x00102030};
        int[] zeroDst = RuntimeTextureCap.downscalePixelsAlphaBox(zeroAlpha, 2, 2, 1, 1);
        assertEquals(0x00102030, zeroDst[0]);

        // Crisp 4x4 checkerboard of 2x2 solid tiles reduces losslessly to 2x2
        int c1 = 0xFF112233;
        int c2 = 0xFF445566;
        int[] checker = {
            c1, c1, c2, c2,
            c1, c1, c2, c2,
            c2, c2, c1, c1,
            c2, c2, c1, c1
        };
        assertArrayEquals(
                new int[] {c1, c2, c2, c1},
                RuntimeTextureCap.downscalePixelsAlphaBox(checker, 4, 4, 2, 2));
    }

    @Test
    void compactMipArrayClosesMipLevelsWhileRetainingBaseAndHandlingAliases() {
        FakeImage base = new FakeImage("mip0", false);
        FakeImage mip1 = new FakeImage("mip1", true); // throws on close; must not abort mip2
        FakeImage mip2 = new FakeImage("mip2", false);
        FakeImage[] arr = {base, null, base, mip1, mip2};
        List<FakeImage> retained = new ArrayList<>();

        int closed = RuntimeTextureCap.compactMipArrayForTest(arr, retained);
        assertEquals(1, retained.size());
        assertSame(base, retained.get(0));
        assertFalse(base.closed, "Level 0 must stay open for downstream CPU pixel readers");
        assertTrue(mip1.closed);
        assertTrue(mip2.closed);
        assertEquals(1, closed); // mip2 succeeded; mip1 threw after setting closed=true

        List<FakeImage> single = new ArrayList<>();
        assertEquals(0, RuntimeTextureCap.compactMipArrayForTest(new FakeImage[] {base}, single));
        assertSame(base, single.get(0));
        assertFalse(base.closed);
    }

    @Test
    void mixinsRegisteredClientOnlyAndSatisfyJava25Rules() throws Exception {
        Set<String> expected = Set.of(
                "SpriteLoaderMixin",
                "SpriteContentsCapAccessor",
                "TextureContentsCapMixin",
                "TextureAtlasMipReleaseMixin");
        Set<String> found = new HashSet<>();
        try (var in = getClass().getClassLoader().getResourceAsStream("oalgocraft_client.mixins.json")) {
            assertNotNull(in);
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            JsonArray client = root.getAsJsonArray("client");
            assertNotNull(client);
            for (var el : client) {
                String name = el.getAsString();
                if (expected.contains(name)) {
                    found.add(name);
                }
            }
        }
        assertEquals(expected, found, "All texture cap mixins must be registered in client list");

        // Verify zero @Overwrite and public-only interface methods across new mixins
        for (String path : new String[] {
            "com/oalgocraft/client/mixin/SpriteLoaderMixin.class",
            "com/oalgocraft/client/mixin/SpriteContentsCapAccessor.class",
            "com/oalgocraft/client/mixin/TextureContentsCapMixin.class",
            "com/oalgocraft/client/mixin/TextureAtlasMipReleaseMixin.class"
        }) {
            ClassNode cn = readClassNode(path);
            boolean isInterface = (cn.access & Opcodes.ACC_INTERFACE) != 0;
            for (MethodNode m : cn.methods) {
                if (isInterface) {
                    assertTrue(
                            (m.access & Opcodes.ACC_PUBLIC) != 0,
                            path + "." + m.name + " must be public in interface mixin");
                }
                if (m.visibleAnnotations != null) {
                    for (AnnotationNode ann : m.visibleAnnotations) {
                        assertFalse(
                                "Lorg/spongepowered/asm/mixin/Overwrite;".equals(ann.desc),
                                "Zero @Overwrite allowed in " + path);
                    }
                }
            }
        }
    }

    private static ClassNode readClassNode(String resourcePath) throws Exception {
        try (var in = RuntimeTextureCapTest.class.getClassLoader().getResourceAsStream(resourcePath)) {
            assertNotNull(in, "Missing compiled class: " + resourcePath);
            ClassNode cn = new ClassNode();
            new ClassReader(in.readAllBytes()).accept(cn, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG);
            return cn;
        }
    }
}
