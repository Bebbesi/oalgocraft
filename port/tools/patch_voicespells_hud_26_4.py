#!/usr/bin/env python3
"""Hide the VoiceSpells disarmed HUD mic chip when idle (IronsSpellbooks-Suite-26.4.jar).

Root cause:
  In com.niko.voicespells.client.ClientEvents$HudOverlay.drawMicChip(
      GuiGraphicsExtractor, Font, int, int, boolean), the overlay unconditionally
  draws the #585858 disarmed indicator dot and the #B0000000 empty VU-meter track
  at the configured HUD corner even when VoiceController is disarmed and not
  transcribing.

Fix:
  Inject an early return guard at the head of drawMicChip:
      if (!VoiceController.isArmed() && !VoiceController.isTranscribing()) return;

  This hides the idle disarmed dot + empty bar while preserving full live HUD
  rendering whenever VoiceSpells is armed or transcribing, and leaves
  drawToastIfActive and drawHistoryStrip in render(...) untouched.

Usage:
  python port/tools/patch_voicespells_hud_26_4.py --check <jar_or_mods_dir> [--asm-dir DIR]
  python port/tools/patch_voicespells_hud_26_4.py --apply <jar_or_mods_dir> [--asm-dir DIR]
  python port/tools/patch_voicespells_hud_26_4.py --self-test [jar_or_mods_dir] [--asm-dir DIR]

Exit codes:
  --check:     0 already patched, 1 unpatched, 2 invalid jar or unexpected bytecode
  --apply:     0 patched or already patched, 2 error
  --self-test: 0 all checks and JVM unit tests passed, 1 failure
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_jars,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

JAR_NAME = "IronsSpellbooks-Suite-26.4.jar"
TARGET_CLASS = "com/niko/voicespells/client/ClientEvents$HudOverlay.class"

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchVoiceSpellsHud {
    static final String HUD_CLASS = "com/niko/voicespells/client/ClientEvents$HudOverlay";
    static final String VOICE_CONTROLLER = "com/niko/voicespells/client/VoiceController";
    static final String GUI_EXTRACTOR = "net/minecraft/client/gui/GuiGraphicsExtractor";
    static final String DRAW_MIC_CHIP_NAME = "drawMicChip";
    static final String DRAW_MIC_CHIP_DESC =
        "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lnet/minecraft/client/gui/Font;IIZ)V";
    static final String RENDER_NAME = "render";
    static final String RENDER_DESC = "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V";

    static boolean isRealInsn(AbstractInsnNode n) {
        int t = n.getType();
        return t != AbstractInsnNode.LABEL
            && t != AbstractInsnNode.LINE
            && t != AbstractInsnNode.FRAME;
    }

    static List<AbstractInsnNode> realInsns(InsnList list) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (isRealInsn(n)) {
                out.add(n);
            }
        }
        return out;
    }

    static boolean isStaticCall(AbstractInsnNode n, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == Opcodes.INVOKESTATIC
            && m.owner.equals(owner)
            && m.name.equals(name)
            && m.desc.equals(desc);
    }

    static boolean isVirtualCall(AbstractInsnNode n, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == Opcodes.INVOKEVIRTUAL
            && m.owner.equals(owner)
            && m.name.equals(name)
            && m.desc.equals(desc);
    }

    static MethodNode findUniqueMethod(ClassNode cn, String name, String desc) {
        MethodNode found = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) {
                if (found != null) {
                    throw new IllegalStateException("Duplicate method: " + cn.name + "." + name + desc);
                }
                found = m;
            }
        }
        if (found == null) {
            throw new IllegalStateException("Missing method: " + cn.name + "." + name + desc);
        }
        return found;
    }

    static void verifyRenderIntact(ClassNode cn) {
        MethodNode render = findUniqueMethod(cn, RENDER_NAME, RENDER_DESC);
        boolean callsMic = false;
        boolean callsToast = false;
        boolean callsHistory = false;
        for (AbstractInsnNode n = render.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals(HUD_CLASS)) {
                if (m.name.equals(DRAW_MIC_CHIP_NAME) && m.desc.equals(DRAW_MIC_CHIP_DESC)) {
                    callsMic = true;
                } else if (m.name.equals("drawToastIfActive")) {
                    callsToast = true;
                } else if (m.name.equals("drawHistoryStrip")) {
                    callsHistory = true;
                }
            }
        }
        if (!callsMic || !callsToast || !callsHistory) {
            throw new IllegalStateException(
                "Unexpected render() structure: mic=" + callsMic + " toast=" + callsToast + " history=" + callsHistory
            );
        }
    }

    static boolean isAlreadyPatched(MethodNode m) {
        List<AbstractInsnNode> seq = realInsns(m.instructions);
        if (seq.size() < 6) {
            return false;
        }
        if (!isStaticCall(seq.get(0), VOICE_CONTROLLER, "isArmed", "()Z")) return false;
        if (!(seq.get(1) instanceof JumpInsnNode j1) || j1.getOpcode() != Opcodes.IFNE) return false;
        if (!isStaticCall(seq.get(2), VOICE_CONTROLLER, "isTranscribing", "()Z")) return false;
        if (!(seq.get(3) instanceof JumpInsnNode j2) || j2.getOpcode() != Opcodes.IFNE) return false;
        if (j1.label != j2.label) return false;
        if (seq.get(4).getOpcode() != Opcodes.RETURN) return false;
        return isStaticCall(seq.get(5), VOICE_CONTROLLER, "isArmed", "()Z");
    }

    static void verifyUnpatchedShape(MethodNode m) {
        List<AbstractInsnNode> seq = realInsns(m.instructions);
        if (seq.size() < 4) {
            throw new IllegalStateException("drawMicChip too short: " + seq.size());
        }
        if (!isStaticCall(seq.get(0), VOICE_CONTROLLER, "isArmed", "()Z")) {
            throw new IllegalStateException("drawMicChip does not start with VoiceController.isArmed()");
        }
        if (!(seq.get(1) instanceof VarInsnNode v) || v.getOpcode() != Opcodes.ISTORE) {
            throw new IllegalStateException("drawMicChip instruction 1 is not ISTORE");
        }
        boolean hasTranscribing = false;
        boolean hasFill = false;
        for (AbstractInsnNode n : seq) {
            if (isStaticCall(n, VOICE_CONTROLLER, "isTranscribing", "()Z")) {
                hasTranscribing = true;
            }
            if (isVirtualCall(n, GUI_EXTRACTOR, "fill", "(IIIII)V")) {
                hasFill = true;
            }
        }
        if (!hasTranscribing || !hasFill) {
            throw new IllegalStateException(
                "Unexpected drawMicChip body: transcribing=" + hasTranscribing + " fill=" + hasFill
            );
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            throw new IllegalArgumentException("Expected <in.class> <out.class>");
        }
        Path inPath = Path.of(args[0]);
        Path outPath = Path.of(args[1]);
        byte[] input = Files.readAllBytes(inPath);

        ClassReader cr = new ClassReader(input);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        if (!HUD_CLASS.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class name: " + cn.name);
        }
        verifyRenderIntact(cn);
        MethodNode drawMicChip = findUniqueMethod(cn, DRAW_MIC_CHIP_NAME, DRAW_MIC_CHIP_DESC);

        if (isAlreadyPatched(drawMicChip)) {
            System.out.println("STATUS=ALREADY_PATCHED");
            return;
        }
        verifyUnpatchedShape(drawMicChip);

        // Inject HEAD guard:
        //   if (!VoiceController.isArmed() && !VoiceController.isTranscribing()) return;
        LabelNode cont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VOICE_CONTROLLER, "isArmed", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, cont));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VOICE_CONTROLLER, "isTranscribing", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, cont));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(cont);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        drawMicChip.instructions.insert(guard);

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();

        // Re-read serialized output and verify both CheckClassAdapter and BasicVerifier.
        ClassReader outCr = new ClassReader(out);
        outCr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode outCn = new ClassNode(Opcodes.ASM9);
        outCr.accept(outCn, 0);
        for (MethodNode m : outCn.methods) {
            new Analyzer<>(new BasicVerifier()).analyze(outCn.name, m);
        }
        if (!isAlreadyPatched(findUniqueMethod(outCn, DRAW_MIC_CHIP_NAME, DRAW_MIC_CHIP_DESC))) {
            throw new IllegalStateException("Post-patch verification failed: guard not detected");
        }
        verifyRenderIntact(outCn);

        Files.write(outPath, out);
        System.out.println("STATUS=PATCHED");
    }
}
"""

JAVA_UNIT_TEST_HARNESS = r"""
import java.lang.reflect.Constructor;
import java.lang.reflect.Method;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;

public final class HudOverlayUnitTest {
    static final String HUD_CLASS_DOT = "com.niko.voicespells.client.ClientEvents$HudOverlay";

    static final class IsolatedClassLoader extends ClassLoader {
        private final Map<String, byte[]> classes;

        IsolatedClassLoader(ClassLoader parent, Map<String, byte[]> classes) {
            super(parent);
            this.classes = classes;
        }

        @Override
        protected Class<?> findClass(String name) throws ClassNotFoundException {
            byte[] data = classes.get(name);
            if (data != null) {
                return defineClass(name, data, 0, data.length);
            }
            return super.findClass(name);
        }

        @Override
        protected Class<?> loadClass(String name, boolean resolve) throws ClassNotFoundException {
            if (classes.containsKey(name)) {
                Class<?> c = findLoadedClass(name);
                if (c == null) {
                    c = findClass(name);
                }
                if (resolve) {
                    resolveClass(c);
                }
                return c;
            }
            return super.loadClass(name, resolve);
        }
    }

    static void check(boolean cond, String msg) {
        if (!cond) {
            throw new AssertionError("ASSERTION_FAILED: " + msg);
        }
    }

    static void invokeDrawMicChip(byte[] hudBytes, boolean armed, boolean transcribing, float level,
                                  int expectedFills, int expectedTexts, String label) throws Exception {
        com.niko.voicespells.client.VoiceController.armed = armed;
        com.niko.voicespells.client.VoiceController.transcribing = transcribing;
        com.niko.voicespells.client.VoiceController.level = level;
        com.niko.voicespells.client.VoiceController.silent = false;
        com.niko.voicespells.client.VoiceController.audioLevelCalls = 0;

        IsolatedClassLoader cl = new IsolatedClassLoader(
            HudOverlayUnitTest.class.getClassLoader(),
            Map.of(HUD_CLASS_DOT, hudBytes)
        );
        Class<?> hudCls = Class.forName(HUD_CLASS_DOT, true, cl);
        Constructor<?> ctor = hudCls.getDeclaredConstructor();
        ctor.setAccessible(true);
        Object hud = ctor.newInstance();
        Method drawMicChip = hudCls.getDeclaredMethod(
            "drawMicChip",
            net.minecraft.client.gui.GuiGraphicsExtractor.class,
            net.minecraft.client.gui.Font.class,
            int.class,
            int.class,
            boolean.class
        );
        drawMicChip.setAccessible(true);

        net.minecraft.client.gui.GuiGraphicsExtractor g = new net.minecraft.client.gui.GuiGraphicsExtractor();
        net.minecraft.client.gui.Font font = new net.minecraft.client.gui.Font();
        drawMicChip.invoke(hud, g, font, 10, 200, true);

        check(g.fillCalls == expectedFills,
            label + ": expected fillCalls=" + expectedFills + " got " + g.fillCalls);
        check(g.textCalls == expectedTexts,
            label + ": expected textCalls=" + expectedTexts + " got " + g.textCalls);
        if (expectedFills == 0) {
            check(com.niko.voicespells.client.VoiceController.audioLevelCalls == 0,
                label + ": expected audioLevelCalls=0 got "
                + com.niko.voicespells.client.VoiceController.audioLevelCalls);
        }
    }

    public static void main(String[] args) throws Exception {
        byte[] patchedBytes = Files.readAllBytes(Path.of(args[0]));
        byte[] unpatchedBytes = args.length > 1 ? Files.readAllBytes(Path.of(args[1])) : null;

        // 1. Verify disarmed + idle returns early without calling fill() or audioLevel().
        invokeDrawMicChip(patchedBytes, false, false, 0.0f, 0, 0, "patched_disarmed_idle");

        // 2. Verify armed + idle draws dot + VU-meter track + active VU-meter bar (3 fill calls).
        invokeDrawMicChip(patchedBytes, true, false, 0.5f, 3, 0, "patched_armed_active");

        // 3. Verify armed + zero level draws dot + VU-meter track (2 fill calls).
        invokeDrawMicChip(patchedBytes, true, false, 0.0f, 2, 0, "patched_armed_quiet");

        // 4. Verify disarmed + transcribing draws dot + VU-meter track + calibrating text (2 fills, 1 text).
        invokeDrawMicChip(patchedBytes, false, true, 0.0f, 2, 1, "patched_transcribing");

        // 5. Verify armed + transcribing draws dot + track + active bar + calibrating text (3 fills, 1 text).
        invokeDrawMicChip(patchedBytes, true, true, 0.5f, 3, 1, "patched_armed_transcribing");

        // 6. When unpatched baseline bytes differ from patched, confirm unpatched drew while disarmed+idle.
        if (unpatchedBytes != null && !java.util.Arrays.equals(unpatchedBytes, patchedBytes)) {
            invokeDrawMicChip(unpatchedBytes, false, false, 0.0f, 2, 0, "unpatched_disarmed_idle_draws");
        }

        System.out.println("UNIT_TESTS=PASS");
    }
}
"""

JAVA_TEST_STUBS: dict[str, str] = {
    "net/neoforged/neoforge/client/gui/HudLayer.java": """
package net.neoforged.neoforge.client.gui;
public interface HudLayer {}
""",
    "net/minecraft/network/chat/Component.java": """
package net.minecraft.network.chat;
public interface Component {
    static MutableComponent translatable(String key) { return new MutableComponent(key); }
}
""",
    "net/minecraft/network/chat/MutableComponent.java": """
package net.minecraft.network.chat;
public class MutableComponent implements Component {
    private final String text;
    public MutableComponent(String text) { this.text = text; }
    public String getString() { return text; }
}
""",
    "net/minecraft/client/gui/Font.java": """
package net.minecraft.client.gui;
public class Font {
    public int width(String s) { return s == null ? 0 : s.length() * 6; }
}
""",
    "net/minecraft/client/gui/GuiGraphicsExtractor.java": """
package net.minecraft.client.gui;
public class GuiGraphicsExtractor {
    public int fillCalls;
    public int textCalls;
    public void fill(int x0, int y0, int x1, int y1, int color) { fillCalls++; }
    public void text(Font font, String text, int x, int y, int color, boolean dropShadow) { textCalls++; }
}
""",
    "com/mojang/blaze3d/platform/Window.java": """
package com.mojang.blaze3d.platform;
public class Window {
    public int getGuiScaledWidth() { return 640; }
    public int getGuiScaledHeight() { return 360; }
}
""",
    "net/minecraft/client/gui/Hud.java": """
package net.minecraft.client.gui;
public class Hud {
    public boolean isHidden() { return false; }
}
""",
    "net/minecraft/client/gui/screens/Screen.java": """
package net.minecraft.client.gui.screens;
public class Screen {}
""",
    "net/minecraft/client/gui/Gui.java": """
package net.minecraft.client.gui;
import net.minecraft.client.gui.screens.Screen;
public class Gui {
    public Hud hud = new Hud();
    public Screen screen() { return null; }
}
""",
    "net/minecraft/client/player/LocalPlayer.java": """
package net.minecraft.client.player;
public class LocalPlayer {}
""",
    "net/minecraft/client/Minecraft.java": """
package net.minecraft.client;
import com.mojang.blaze3d.platform.Window;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.Gui;
import net.minecraft.client.player.LocalPlayer;
public class Minecraft {
    private static final Minecraft INSTANCE = new Minecraft();
    private final Window window = new Window();
    public Gui gui = new Gui();
    public LocalPlayer player = new LocalPlayer();
    public Font font = new Font();
    public static Minecraft getInstance() { return INSTANCE; }
    public Window getWindow() { return window; }
}
""",
    "com/niko/voicespells/VoiceSpellsConfig.java": """
package com.niko.voicespells;
public final class VoiceSpellsConfig {
    public enum Corner { TOP_LEFT, TOP_RIGHT, BOTTOM_LEFT, BOTTOM_RIGHT }
    public static float cOpacity = 1.0f;
    public static Corner cHudCorner = Corner.BOTTOM_LEFT;
    public static int cHudOffsetX = 6;
    public static int cHudOffsetY = 6;
    public static boolean cShowMisses = false;
    public static boolean cAlwaysShowHeard = false;
}
""",
    "com/niko/voicespells/client/VoiceController.java": """
package com.niko.voicespells.client;
import java.util.Collections;
import java.util.List;
public final class VoiceController {
    public static final class HistoryEntry {
        public long nanoTime() { return 0L; }
    }
    public static final class AliasSuggestion {
        public long shownAtNanos() { return 0L; }
    }
    public static boolean armed;
    public static boolean transcribing;
    public static float level;
    public static boolean silent;
    public static int audioLevelCalls;
    public static boolean isArmed() { return armed; }
    public static boolean isTranscribing() { return transcribing; }
    public static float audioLevel() { audioLevelCalls++; return level; }
    public static boolean deviceSilent() { return silent; }
    public static boolean isHudVisible() { return true; }
    public static List<HistoryEntry> spellHistory() { return Collections.emptyList(); }
    public static String queuedSpellDisplay() { return ""; }
    public static String lastHeard() { return ""; }
    public static AliasSuggestion lastSuggestion() { return null; }
    public static void clearSuggestion() {}
}
""",
}

JAVA_SYNTHETIC_HUD = r"""
package com.niko.voicespells.client;
import com.niko.voicespells.VoiceSpellsConfig;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.network.chat.Component;
import net.neoforged.neoforge.client.gui.HudLayer;

public final class ClientEvents {
    static final class HudOverlay implements HudLayer {
        private static boolean rightAligned = false;

        private HudOverlay() {}

        private void drawMicChip(GuiGraphicsExtractor g, Font font, int anchorX, int y, boolean isBottom) {
            boolean armed = VoiceController.isArmed();
            float level = VoiceController.audioLevel();
            boolean hot = armed && level > 0.02f;
            boolean calibrating = VoiceController.isTranscribing();
            boolean silent = !calibrating && VoiceController.deviceSilent();
            int dotColor = silent ? -40602 : calibrating ? -19641 : !armed ? -10987432 : hot ? -1 : -6250336;
            String tail = calibrating
                ? Component.translatable("voicespells.hud.calibrating").getString()
                : silent ? Component.translatable("voicespells.hud.mic_silent").getString() : "";
            int chipW = 39 + (tail.isEmpty() ? 0 : 4 + font.width(tail)) + 5;
            int x = rightAligned ? anchorX - chipW : anchorX;
            int screenH = Minecraft.getInstance().getWindow().getGuiScaledHeight();
            int chipY = Math.max(0, Math.min(screenH - 14, y + (isBottom ? 17 : -17)));
            float a = Math.max(0.0f, Math.min(1.0f, VoiceSpellsConfig.cOpacity));
            int dotX = x + 5;
            int dotY = chipY + 5;
            g.fill(dotX, dotY, dotX + 4, dotY + 4, dotColor);
            int meterX = dotX + 8;
            int meterY = chipY + 5;
            g.fill(meterX, meterY, meterX + 26, meterY + 4, -1342177280);
            if (armed && level > 0.0f) {
                int filled = Math.max(1, Math.min(26, Math.round(level * 26.0f)));
                g.fill(meterX, meterY, meterX + filled, meterY + 4, dotColor);
            }
            if (!tail.isEmpty() && a >= 0.0f) {
                g.text(font, tail, meterX + 30, chipY + 3, silent ? -40602 : -1, true);
            }
        }

        public void render(GuiGraphicsExtractor g) {
            Minecraft mc = Minecraft.getInstance();
            drawMicChip(g, mc.font, 6, 300, true);
            drawToastIfActive(g, mc.font, 6, 300);
            drawHistoryStrip(g, mc.font, 6, 300, true);
        }

        private static void drawToastIfActive(GuiGraphicsExtractor g, Font font, int x, int y) {}
        private static void drawHistoryStrip(GuiGraphicsExtractor g, Font font, int x, int y, boolean isBottom) {}
    }
}
"""


def resolve_jar(path: Path) -> Path:
    if path.is_dir():
        return path / JAR_NAME
    return path


def rewrite_jar_safe(jar_path: Path, replacements: dict[str, bytes]) -> int:
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    stripped_sigs = 0
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        stripped_sigs += 1
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    is_nested_jar = info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                    if info.is_dir() or is_nested_jar or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    write_zip_entry(zout, out_info, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
            for info in zchk.infolist():
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                    if info.compress_type != zipfile.ZIP_STORED:
                        raise ValueError(f"Nested jar not ZIP_STORED: {info.filename}")
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
        return stripped_sigs
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def compute_replacement(jar: Path, asm_cp: str) -> tuple[bytes | None, str]:
    """Return (patched_class_bytes_or_None, log_line). None means already patched."""
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="voicespells_hud_") as td:
        tmp = Path(td)
        in_cls = tmp / "HudOverlay.in.class"
        out_cls = tmp / "HudOverlay.out.class"
        with zipfile.ZipFile(jar, "r") as zf:
            if TARGET_CLASS not in zf.namelist():
                raise RuntimeError(f"Missing {TARGET_CLASS} in {jar.name}")
            in_cls.write_bytes(zf.read(TARGET_CLASS))
        src = tmp / "PatchVoiceSpellsHud.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        res_c = subprocess.run(
            [javac, "-cp", asm_cp, "-d", str(tmp), str(src)],
            capture_output=True,
            text=True,
        )
        if res_c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{res_c.stdout}\n{res_c.stderr}")
        res_r = subprocess.run(
            [java, "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchVoiceSpellsHud", str(in_cls), str(out_cls)],
            capture_output=True,
            text=True,
        )
        if res_r.returncode != 0:
            raise RuntimeError(f"PatchVoiceSpellsHud failed:\n{res_r.stdout}\n{res_r.stderr}")
        if out_cls.is_file():
            return out_cls.read_bytes(), res_r.stdout.strip()
        return None, res_r.stdout.strip()


def apply_patch(jar: Path, asm_cp: str) -> tuple[bool, str]:
    patched, log = compute_replacement(jar, asm_cp)
    if patched is None:
        return False, log
    stripped = rewrite_jar_safe(jar, {TARGET_CLASS: patched})
    if stripped:
        log += f" stripped_sigs={stripped}"
    return True, log


def run_behavioral_unit_tests(patched_bytes: bytes, unpatched_bytes: bytes | None) -> str:
    """Execute JVM unit tests with -Xverify:all against the actual patched HudOverlay class."""
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="voicespells_hud_ut_") as td:
        tmp = Path(td)
        src_root = tmp / "src"
        classes_dir = tmp / "classes"
        classes_dir.mkdir(parents=True, exist_ok=True)
        java_files: list[str] = []
        for rel, content in JAVA_TEST_STUBS.items():
            f = src_root / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(content, encoding="utf-8")
            java_files.append(str(f))
        harness = src_root / "HudOverlayUnitTest.java"
        harness.write_text(JAVA_UNIT_TEST_HARNESS, encoding="utf-8")
        java_files.append(str(harness))

        res_c = subprocess.run(
            [javac, "-d", str(classes_dir), *java_files],
            capture_output=True,
            text=True,
        )
        if res_c.returncode != 0:
            raise RuntimeError(f"unit-test javac failed:\n{res_c.stdout}\n{res_c.stderr}")

        patched_path = tmp / "patched.class"
        patched_path.write_bytes(patched_bytes)
        args = [java, "-Xverify:all", "-cp", str(classes_dir), "HudOverlayUnitTest", str(patched_path)]
        if unpatched_bytes is not None:
            unpatched_path = tmp / "unpatched.class"
            unpatched_path.write_bytes(unpatched_bytes)
            args.append(str(unpatched_path))

        res_r = subprocess.run(args, capture_output=True, text=True)
        if res_r.returncode != 0:
            raise RuntimeError(f"unit-test java failed:\n{res_r.stdout}\n{res_r.stderr}")
        return res_r.stdout.strip()


def build_synthetic_jar(out_jar: Path) -> None:
    """Build a synthetic JAR with an unpatched HudOverlay class for JAR-less --self-test runs."""
    javac, _ = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="voicespells_hud_syn_") as td:
        tmp = Path(td)
        src_root = tmp / "src"
        classes_dir = tmp / "classes"
        classes_dir.mkdir(parents=True, exist_ok=True)
        java_files: list[str] = []
        for rel, content in JAVA_TEST_STUBS.items():
            f = src_root / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(content, encoding="utf-8")
            java_files.append(str(f))
        ce = src_root / "com/niko/voicespells/client/ClientEvents.java"
        ce.parent.mkdir(parents=True, exist_ok=True)
        ce.write_text(JAVA_SYNTHETIC_HUD, encoding="utf-8")
        java_files.append(str(ce))
        res_c = subprocess.run(
            [javac, "-d", str(classes_dir), *java_files],
            capture_output=True,
            text=True,
        )
        if res_c.returncode != 0:
            raise RuntimeError(f"synthetic javac failed:\n{res_c.stdout}\n{res_c.stderr}")
        hud_cls = classes_dir / TARGET_CLASS
        with zipfile.ZipFile(out_jar, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(TARGET_CLASS, hud_cls.read_bytes())


def self_test(jar: Path | None, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory(prefix="voicespells_hud_st_") as td:
        tmp = Path(td)
        if jar is None:
            source_jar = tmp / JAR_NAME
            build_synthetic_jar(source_jar)
        else:
            source_jar = jar

        first = tmp / "first.jar"
        second = tmp / "second.jar"
        shutil.copy2(source_jar, first)
        shutil.copy2(source_jar, second)

        with zipfile.ZipFile(source_jar, "r") as zorig:
            orig_bytes = zorig.read(TARGET_CLASS)

        changed1, log1 = apply_patch(first, asm_cp)
        digest1 = sha256_file(first)
        changed2, log2 = apply_patch(first, asm_cp)
        idempotent = (not changed2) and (sha256_file(first) == digest1)

        pending_after, _ = compute_replacement(first, asm_cp)
        check_ok = pending_after is None

        apply_patch(second, asm_cp)
        deterministic = sha256_file(second) == digest1

        with zipfile.ZipFile(source_jar, "r") as old, zipfile.ZipFile(first, "r") as new:
            expected_names = [n for n in old.namelist() if not is_signature_entry(n)]
            same_names = expected_names == new.namelist()
            other_diff = [n for n in expected_names if n != TARGET_CLASS and old.read(n) != new.read(n)]
            no_sigs = not any(is_signature_entry(n) for n in new.namelist())
            nested_stored = all(
                info.compress_type == zipfile.ZIP_STORED
                for info in new.infolist()
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
            )
            bad = new.testzip()
            patched_bytes = new.read(TARGET_CLASS)

        ut_out = run_behavioral_unit_tests(patched_bytes, orig_bytes)
        ut_ok = "UNIT_TESTS=PASS" in ut_out

        print(f"APPLY_1: {log1} | APPLY_2: {log2} | {ut_out}")
        print(
            f"SELF_TEST: changed={changed1} IDEM={idempotent} DET={deterministic} "
            f"CHECK_OK={check_ok} UNIT_OK={ut_ok} names={same_names} "
            f"other_diff={len(other_diff)} no_sigs={no_sigs} nested_stored={nested_stored} testzip={bad}"
        )
        ok = (
            idempotent
            and deterministic
            and check_ok
            and ut_ok
            and same_names
            and not other_diff
            and no_sigs
            and nested_stored
            and bad is None
        )
        return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 iff already patched; never modifies jar")
    mode.add_argument("--apply", action="store_true", help="Apply patch atomically in place (idempotent)")
    mode.add_argument("--self-test", action="store_true", help="Run idempotency, determinism, and JVM unit tests")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 jars")
    parser.add_argument("jar", nargs="?", type=Path, help=f"Path to {JAR_NAME} or mods directory")
    args = parser.parse_args()

    asm_cp = os.pathsep.join(str(p) for p in find_asm_jars(args.asm_dir))

    if args.self_test:
        target = resolve_jar(args.jar) if args.jar is not None else None
        if target is not None and not target.is_file():
            print(f"ERROR: jar not found: {target}", file=sys.stderr)
            return 2
        return self_test(target, asm_cp)

    if args.jar is None:
        print("ERROR: jar path is required for --check / --apply", file=sys.stderr)
        return 2
    jar = resolve_jar(args.jar)
    if not jar.is_file():
        print(f"ERROR: jar not found: {jar}", file=sys.stderr)
        return 2

    try:
        if args.check:
            patched, log = compute_replacement(jar, asm_cp)
            pending = patched is not None
            print(f"{'UNPATCHED' if pending else 'PATCHED'}: {jar.name} | {log}")
            return 1 if pending else 0
        changed, log = apply_patch(jar, asm_cp)
        print(f"{'PATCHED_OK' if changed else 'ALREADY_PATCHED'}: {jar.name} sha256={sha256_file(jar)} | {log}")
        return 0
    except (OSError, ValueError, zipfile.BadZipFile, RuntimeError) as exc:
        print(f"ERROR {jar.name}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
