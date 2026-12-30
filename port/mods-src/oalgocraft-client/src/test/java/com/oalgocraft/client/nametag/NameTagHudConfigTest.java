package com.oalgocraft.client.nametag;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.client.util.PotatoMode;
import java.io.InputStream;
import java.lang.classfile.ClassFile;
import java.lang.classfile.ClassModel;
import java.lang.classfile.MethodModel;
import java.lang.classfile.instruction.InvokeInstruction;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.FileTime;
import java.util.List;
import java.util.stream.Stream;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class NameTagHudConfigTest {
    @TempDir
    Path tempDir;

    @AfterEach
    void tearDown() {
        NameTagTweakConfig.setConfigDirForTest(tempDir);
        NameTagTweakConfig.resetDefaults();
        NameTagTweakConfig.setConfigDirForTest(null);
    }

    @Test
    void uiThemeCyclesAndResolvesKeys() {
        UiTheme t = UiTheme.VRCHAT;
        assertEquals(UiTheme.CYBERPUNK, t.next());
        for (int i = 0; i < UiTheme.values().length; i++) {
            t = t.next();
        }
        assertEquals(UiTheme.VRCHAT, t);
        assertEquals(UiTheme.CYBERPUNK, UiTheme.fromKey("CYBERPUNK"));
        assertEquals(UiTheme.VRCHAT, UiTheme.fromKey("does-not-exist"));
        assertEquals(UiTheme.VRCHAT, UiTheme.fromKey(null));
    }

    @Test
    void textColorPresetCyclesAndResolvesKeys() {
        TextColorPreset p = TextColorPreset.THEME;
        for (int i = 0; i < TextColorPreset.values().length; i++) {
            p = p.next();
        }
        assertEquals(TextColorPreset.THEME, p);
        assertEquals(TextColorPreset.CYBER_YELLOW, TextColorPreset.fromKey("yellow"));
        assertEquals(TextColorPreset.THEME, TextColorPreset.fromKey("unknown"));
    }

    @Test
    void resolveTextArgbPreservesAlphaAndTeamColor() {
        NameTagTweakConfig.uiTheme = UiTheme.CYBERPUNK;
        NameTagTweakConfig.textColor = TextColorPreset.THEME;

        // White text adopts theme default color while preserving SEE_THROUGH alpha
        assertEquals(0x20FCEE0A, NameTagTweakConfig.resolveTextArgb(0x20FFFFFF));
        // Non-white custom/team color is preserved when preset is THEME
        assertEquals(0xFF55FF55, NameTagTweakConfig.resolveTextArgb(0xFF55FF55));

        // Explicit color preset overrides both white and custom colors, preserving alpha
        NameTagTweakConfig.textColor = TextColorPreset.MAGENTA;
        assertEquals(0x80FF2A6D, NameTagTweakConfig.resolveTextArgb(0x8055FF55));
    }

    @Test
    void plateTintArgbClampsAndMultiplies() {
        NameTagTweakConfig.plateOpacity = 1.50f;
        assertEquals(0xFFFFFFFF, NameTagTweakConfig.plateTintArgb(1.0f));
        assertEquals(0x8CFFFFFF, NameTagTweakConfig.plateTintArgb(0.55f));

        NameTagTweakConfig.plateOpacity = 0.05f;
        int clamped = (NameTagTweakConfig.plateTintArgb(1.0f) >>> 24) & 0xFF;
        assertEquals(Math.round(0.30f * 255.0f), clamped);
    }

    @Test
    void saveReloadAndClampRoundTrip() throws Exception {
        NameTagTweakConfig.setConfigDirForTest(tempDir);
        NameTagTweakConfig.uiTheme = UiTheme.CYBERPUNK;
        NameTagTweakConfig.textColor = TextColorPreset.CYAN;
        NameTagTweakConfig.plateOpacity = 0.75f;
        NameTagTweakConfig.scale = 0.80f;
        NameTagTweakConfig.dropShadow = false;
        NameTagTweakConfig.save();

        // Reset in memory, then reload from disk
        NameTagTweakConfig.uiTheme = UiTheme.MINIMAL;
        NameTagTweakConfig.textColor = TextColorPreset.THEME;
        NameTagTweakConfig.plateOpacity = 1.0f;
        NameTagTweakConfig.dropShadow = true;
        NameTagTweakConfig.load();

        assertEquals(UiTheme.CYBERPUNK, NameTagTweakConfig.uiTheme);
        assertEquals(TextColorPreset.CYAN, NameTagTweakConfig.textColor);
        assertEquals(0.75f, NameTagTweakConfig.plateOpacity, 0.001f);
        assertEquals(0.80f, NameTagTweakConfig.scale, 0.001f);
        assertFalse(NameTagTweakConfig.dropShadow);

        // Verify out-of-range values clamp on reload
        Path cfg = tempDir.resolve("oalgo-nametag-tweak.properties");
        Files.writeString(cfg, "uiTheme=tactical\nplateOpacity=0.05\nscale=9.99\nshowInMenu=true\n", StandardCharsets.UTF_8);
        NameTagTweakConfig.load();
        assertEquals(UiTheme.TACTICAL, NameTagTweakConfig.uiTheme);
        assertEquals(0.30f, NameTagTweakConfig.plateOpacity, 0.001f);
        assertEquals(1.50f, NameTagTweakConfig.scale, 0.001f);
        assertTrue(NameTagTweakConfig.showInMenu);

        // Verify atomic save leaves zero temporary sibling files
        NameTagTweakConfig.save();
        try (Stream<Path> files = Files.list(tempDir)) {
            assertTrue(files.noneMatch(p -> p.getFileName().toString().contains(".tmp.")),
                    "Atomic save must not leave temporary files behind");
        }
    }

    @Test
    void maybeReloadDetectsExternalModificationInTestDir() throws Exception {
        NameTagTweakConfig.setConfigDirForTest(tempDir);
        NameTagTweakConfig.uiTheme = UiTheme.VRCHAT;
        NameTagTweakConfig.save();

        Path cfg = tempDir.resolve("oalgo-nametag-tweak.properties");
        Files.writeString(cfg, "# Opacit\u00e0 UTF-8\nuiTheme=sakura\nscale=1.10\n", StandardCharsets.UTF_8);
        long firstMtime = Files.getLastModifiedTime(cfg).toMillis() + 5_000L;
        Files.setLastModifiedTime(cfg, FileTime.fromMillis(firstMtime));
        NameTagTweakConfig.setConfigDirForTest(tempDir);
        NameTagTweakConfig.maybeReload();

        assertEquals(UiTheme.SAKURA, NameTagTweakConfig.uiTheme);
        assertEquals(1.10f, NameTagTweakConfig.scale, 0.001f);
        assertEquals(UiTheme.SAKURA, NameTagTweakConfig.snapshot().uiTheme());
        assertEquals(1.10f, NameTagTweakConfig.snapshot().scale(), 0.001f);

        // Verify triggerReloadCheck bypasses passive 30s throttle immediately
        Files.writeString(cfg, "uiTheme=synthwave\nscale=0.90\n", StandardCharsets.UTF_8);
        long secondMtime = Math.max(Files.getLastModifiedTime(cfg).toMillis(), firstMtime) + 5_000L;
        Files.setLastModifiedTime(cfg, FileTime.fromMillis(secondMtime));
        NameTagTweakConfig.maybeReload();
        assertEquals(UiTheme.SAKURA, NameTagTweakConfig.snapshot().uiTheme(),
                "Passive maybeReload within 30s window must skip disk stat");
        NameTagTweakConfig.triggerReloadCheck();
        assertEquals(UiTheme.SYNTHWAVE, NameTagTweakConfig.snapshot().uiTheme());
        assertEquals(0.90f, NameTagTweakConfig.snapshot().scale(), 0.001f);
    }

    @Test
    void voiceChatPillOffsetRespectsPotatoModeAndVrcIconHelperLocksFrameZero() throws Exception {
        try {
            PotatoMode.setEnabledForTest(true);
            assertEquals(VrcIconHelper.currentTalkSprite(), VrcIconHelper.currentTalkSprite());
            assertTrue(VrcIconHelper.currentTalkSprite().getPath().endsWith("_0"),
                    "Potato Mode must lock voice talk icon to static frame 0");
            assertNotNull(VrcIconHelper.currentSelfVoiceSprite(true));
        } finally {
            PotatoMode.resetForTest();
        }

        String classRes = "/com/oalgocraft/client/mixin/VoiceChatRenderEventsMixin.class";
        byte[] bytes;
        try (InputStream in = getClass().getResourceAsStream(classRes)) {
            assertNotNull(in, "Missing compiled mixin class: " + classRes);
            bytes = in.readAllBytes();
        }
        ClassModel cm = ClassFile.of().parse(bytes);
        MethodModel offsetMethod = cm.methods().stream()
                .filter(m -> m.methodName().stringValue().equals("oalgo$offsetVoiceIconForPill"))
                .findFirst()
                .orElseThrow();
        List<String> calls = offsetMethod.code().orElseThrow().elementList().stream()
                .filter(InvokeInstruction.class::isInstance)
                .map(InvokeInstruction.class::cast)
                .map(inv -> inv.owner().asInternalName() + "." + inv.name().stringValue())
                .toList();
        assertTrue(calls.contains("com/oalgocraft/client/util/PotatoMode.isEnabled"),
                "VoiceChatRenderEventsMixin.oalgo$offsetVoiceIconForPill must gate pill offset on !PotatoMode.isEnabled(): " + calls);
    }
}
