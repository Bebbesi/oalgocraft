#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for macabre-26.4.jar Vulkan
render-pass texture upload safety (MacabreSkyRenderer + WeatherMixin).

Fixes the MC 26.4 RenderPearl/Vulkan P0 client crash when entering the Macabre
dimension (`macabre:the_pit` / `macabre:limbo`):
  java.lang.IllegalStateException: Close the existing render pass before performing additional commands
    at com.mojang.renderpearl.frontend.FrontendCommandEncoder.writeToTexture(FrontendCommandEncoder.java:300)
    at net.minecraft.client.renderer.texture.TextureManager.getTexture(TextureManager.java:62)
    at com.curseforge.macabrefix.client.MacabreSkyRenderer.tex(MacabreSkyRenderer.java:59)
    at com.curseforge.macabrefix.client.MacabreSkyRenderer.renderSkybox(MacabreSkyRenderer.java:71)

Root cause:
  TextureManager.getTexture(Identifier) lazily uploads SimpleTextures via
  CommandEncoder.writeToTexture on first use. Calling it from inside an open
  Vulkan RenderPass (SkyRendererMixin -> MacabreSkyRenderer.renderSkybox /
  drawCelestial, or WeatherMixin.macabre$bloodRain) violates RenderPearl's
  active-render-pass rule.

Fix (ClassWriter.COMPUTE_MAXS + explicit FrameNodes, ZERO COMPUTE_FRAMES):
1. com/curseforge/macabrefix/client/MacabreSkyRenderer:
   - Adds oalgo$preloadAllTextures() + oalgo$schedulePreload() which queues all 4
     Macabre sky/weather textures (SKYBOX_TEX, SUN_TEX, MOON_TEX, bloodrain.png)
     via Minecraft.getInstance().execute(...) to run on the main render thread
     between frames (outside any RenderPass), automatically surviving F3+T reloads.
   - Wraps tex(Identifier) in try/catch (IllegalStateException) -> schedule preload
     and return null for that single initial frame.
   - Guards null TextureHandle in renderSkybox (returns early) and drawCelestial
     (pops Matrix4fStack and returns cleanly without leaking matrix state).
   - Adds public static oalgo$safeBloodRainTex(TextureManager, Identifier, TextureHandle)
     for WeatherMixin, falling back to vanilla rain texture for that single frame.
2. com/curseforge/macabrefix/mixin/WeatherMixin:
   - Routes TextureManager.getTexture(MACABRE_BLOOD_RAIN) inside macabre$bloodRain
     through MacabreSkyRenderer.oalgo$safeBloodRainTex(...).

Strict bytecode precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "com/curseforge/macabrefix/client/MacabreSkyRenderer.class",
    "com/curseforge/macabrefix/mixin/WeatherMixin.class",
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21MacabreSkyPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String SKY_REL = "com/curseforge/macabrefix/client/MacabreSkyRenderer.class";
    static final String SKY_OWNER = "com/curseforge/macabrefix/client/MacabreSkyRenderer";
    static final String WEATHER_REL = "com/curseforge/macabrefix/mixin/WeatherMixin.class";

    static final String MC_OWNER = "net/minecraft/client/Minecraft";
    static final String TM_OWNER = "net/minecraft/client/renderer/texture/TextureManager";
    static final String TH_OWNER = "net/minecraft/client/renderer/texture/TextureHandle";
    static final String ID_OWNER = "net/minecraft/resources/Identifier";
    static final String RP_OWNER = "com/mojang/renderpearl/api/commands/RenderPass";
    static final String GPUBUF_OWNER = "com/mojang/renderpearl/api/buffers/GpuBuffer";
    static final String GPUSLICE_OWNER = "com/mojang/renderpearl/api/buffers/GpuBufferSlice";
    static final String ASIB_OWNER = "com/mojang/blaze3d/systems/RenderSystem$AutoStorageIndexBuffer";
    static final String POSESTACK_OWNER = "com/mojang/blaze3d/vertex/PoseStack";
    static final String MATSTACK_OWNER = "org/joml/Matrix4fStack";

    static final String PRELOAD_FIELD = "oalgo$preloadQueued";
    static final String PRELOAD_RUN = "oalgo$preloadAllTextures";
    static final String PRELOAD_SCHED = "oalgo$schedulePreload";
    static final String SAFE_RAIN_NAME = "oalgo$safeBloodRainTex";
    static final String SAFE_RAIN_DESC = "(L" + TM_OWNER + ";L" + ID_OWNER + ";L" + TH_OWNER + ";)L" + TH_OWNER + ";";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: V21MacabreSkyPatcher <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int pending = 0;
        pending += patchSkyRenderer(inDir, outDir, checkOnly);
        pending += patchWeatherMixin(inDir, outDir, checkOnly);

        System.out.println("CLASS_PENDING=" + pending);
        if (checkOnly && pending > 0) {
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    private static ClassNode readClass(Path inDir, String rel) throws Exception {
        Path p = inDir.resolve(rel);
        if (!Files.isRegularFile(p)) {
            System.err.println("PRECOND_FAIL: missing class " + rel);
            System.exit(RC_PRECOND_FAIL);
        }
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void writeClassPreserveFrames(Path inDir, Path outDir, String rel, ClassNode cn) throws Exception {
        // Never use COMPUTE_FRAMES; COMPUTE_MAXS preserves all original StackMapTable frames verbatim.
        ClassReader orig = new ClassReader(Files.readAllBytes(inDir.resolve(rel)));
        ClassWriter cw = new ClassWriter(orig, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dst = outDir.resolve(rel);
        Files.createDirectories(dst.getParent());
        Files.write(dst, cw.toByteArray());
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) {
                return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn != null ? insn.getNext() : null;
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    // =========================================================================
    // 1. MacabreSkyRenderer
    // =========================================================================
    private static int patchSkyRenderer(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(inDir, SKY_REL);
        MethodNode texM = findMethod(cn, "tex", "(L" + ID_OWNER + ";)L" + TH_OWNER + ";");
        MethodNode skyboxM = findMethod(cn, "renderSkybox", "(L" + RP_OWNER + ";)V");
        MethodNode celM = findMethod(cn, "drawCelestial",
                "(L" + RP_OWNER + ";L" + GPUBUF_OWNER + ";L" + ID_OWNER + ";L" + POSESTACK_OWNER + ";FFI)V");
        if (texM == null || skyboxM == null || celM == null) {
            System.err.println("PRECOND_FAIL: MacabreSkyRenderer missing expected methods");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean hasField = hasField(cn, PRELOAD_FIELD);
        boolean hasSched = findMethod(cn, PRELOAD_SCHED, "()V") != null;
        boolean hasRun = findMethod(cn, PRELOAD_RUN, "()V") != null;
        boolean hasSafeRain = findMethod(cn, SAFE_RAIN_NAME, SAFE_RAIN_DESC) != null;

        if (hasField && hasSched && hasRun && hasSafeRain) {
            return 0;
        }
        if (hasField || hasSched || hasRun || hasSafeRain) {
            System.err.println("PRECOND_FAIL: MacabreSkyRenderer partially patched");
            System.exit(RC_PRECOND_FAIL);
        }

        // Verify tex(Identifier) call sites in renderSkybox (astore 4) and drawCelestial (astore 11)
        VarInsnNode skyStore = findTexStore(skyboxM, 4);
        VarInsnNode celStore = findTexStore(celM, 11);
        if (skyStore == null || celStore == null) {
            System.err.println("PRECOND_FAIL: MacabreSkyRenderer missing expected tex()->astore sites");
            System.exit(RC_PRECOND_FAIL);
        }

        if (checkOnly) {
            return 1;
        }

        // 1a. Add volatile boolean oalgo$preloadQueued
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
                PRELOAD_FIELD, "Z", null, null));

        // 1b. Add private static void oalgo$preloadAllTextures()
        MethodNode runM = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, PRELOAD_RUN, "()V", null, null);
        InsnList ri = runM.instructions;
        LabelNode runTryStart = new LabelNode();
        LabelNode runTryEnd = new LabelNode();
        LabelNode runCatch = new LabelNode();
        LabelNode runDone = new LabelNode();
        runM.tryCatchBlocks.add(new TryCatchBlockNode(runTryStart, runTryEnd, runCatch, "java/lang/Throwable"));
        ri.add(new InsnNode(Opcodes.ICONST_0));
        ri.add(new FieldInsnNode(Opcodes.PUTSTATIC, SKY_OWNER, PRELOAD_FIELD, "Z"));
        ri.add(runTryStart);
        ri.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC_OWNER, "getInstance", "()L" + MC_OWNER + ";", false));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC_OWNER, "getTextureManager", "()L" + TM_OWNER + ";", false));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 0));
        for (String field : new String[]{"SKYBOX_TEX", "SUN_TEX", "MOON_TEX"}) {
            ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ri.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_OWNER, field, "L" + ID_OWNER + ";"));
            ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TM_OWNER, "getTexture",
                    "(L" + ID_OWNER + ";)L" + TH_OWNER + ";", false));
            ri.add(new InsnNode(Opcodes.POP));
        }
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new LdcInsnNode("macabre:textures/bloodrain.png"));
        ri.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ID_OWNER, "parse",
                "(Ljava/lang/String;)L" + ID_OWNER + ";", false));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TM_OWNER, "getTexture",
                "(L" + ID_OWNER + ";)L" + TH_OWNER + ";", false));
        ri.add(new InsnNode(Opcodes.POP));
        ri.add(runTryEnd);
        ri.add(new JumpInsnNode(Opcodes.GOTO, runDone));
        ri.add(runCatch);
        ri.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
        ri.add(new InsnNode(Opcodes.POP));
        ri.add(runDone);
        ri.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        ri.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(runM);

        // 1c. Add public static void oalgo$schedulePreload()
        MethodNode schedM = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, PRELOAD_SCHED, "()V", null, null);
        InsnList si = schedM.instructions;
        LabelNode schedEnd = new LabelNode();
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_OWNER, PRELOAD_FIELD, "Z"));
        si.add(new JumpInsnNode(Opcodes.IFNE, schedEnd));
        si.add(new InsnNode(Opcodes.ICONST_1));
        si.add(new FieldInsnNode(Opcodes.PUTSTATIC, SKY_OWNER, PRELOAD_FIELD, "Z"));
        si.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC_OWNER, "getInstance", "()L" + MC_OWNER + ";", false));
        Handle bsm = new Handle(
                Opcodes.H_INVOKESTATIC,
                "java/lang/invoke/LambdaMetafactory",
                "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                        + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
                        + "Ljava/lang/invoke/CallSite;",
                false);
        Handle target = new Handle(Opcodes.H_INVOKESTATIC, SKY_OWNER, PRELOAD_RUN, "()V", false);
        si.add(new InvokeDynamicInsnNode("run", "()Ljava/lang/Runnable;", bsm,
                Type.getMethodType("()V"), target, Type.getMethodType("()V")));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC_OWNER, "execute", "(Ljava/lang/Runnable;)V", false));
        si.add(schedEnd);
        si.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        si.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(schedM);

        // 1d. Add public static TextureHandle oalgo$safeBloodRainTex(TextureManager, Identifier, TextureHandle)
        MethodNode rainM = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, SAFE_RAIN_NAME, SAFE_RAIN_DESC, null, null);
        InsnList rni = rainM.instructions;
        LabelNode rTryStart = new LabelNode();
        LabelNode rTryEnd = new LabelNode();
        LabelNode rCatch = new LabelNode();
        rainM.tryCatchBlocks.add(new TryCatchBlockNode(rTryStart, rTryEnd, rCatch, "java/lang/IllegalStateException"));
        rni.add(rTryStart);
        rni.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rni.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rni.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TM_OWNER, "getTexture",
                "(L" + ID_OWNER + ";)L" + TH_OWNER + ";", false));
        rni.add(rTryEnd);
        rni.add(new InsnNode(Opcodes.ARETURN));
        rni.add(rCatch);
        rni.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/IllegalStateException"}));
        rni.add(new InsnNode(Opcodes.POP));
        rni.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SKY_OWNER, PRELOAD_SCHED, "()V", false));
        rni.add(new VarInsnNode(Opcodes.ALOAD, 2));
        rni.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(rainM);

        // 1e. Rewrite private static TextureHandle tex(Identifier) with try/catch (IllegalStateException)
        InsnList ti = new InsnList();
        LabelNode tTryStart = new LabelNode();
        LabelNode tTryEnd = new LabelNode();
        LabelNode tCatch = new LabelNode();
        texM.tryCatchBlocks.clear();
        texM.tryCatchBlocks.add(new TryCatchBlockNode(tTryStart, tTryEnd, tCatch, "java/lang/IllegalStateException"));
        ti.add(tTryStart);
        ti.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC_OWNER, "getInstance", "()L" + MC_OWNER + ";", false));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC_OWNER, "getTextureManager", "()L" + TM_OWNER + ";", false));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TM_OWNER, "getTexture",
                "(L" + ID_OWNER + ";)L" + TH_OWNER + ";", false));
        ti.add(tTryEnd);
        ti.add(new InsnNode(Opcodes.ARETURN));
        ti.add(tCatch);
        ti.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/IllegalStateException"}));
        ti.add(new InsnNode(Opcodes.POP));
        ti.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SKY_OWNER, PRELOAD_SCHED, "()V", false));
        ti.add(new InsnNode(Opcodes.ACONST_NULL));
        ti.add(new InsnNode(Opcodes.ARETURN));
        texM.instructions.clear();
        texM.instructions.add(ti);
        texM.localVariables = null;

        // 1f. Guard tex == null in renderSkybox right after `astore 4`
        InsnList skyGuard = new InsnList();
        LabelNode skyOk = new LabelNode();
        skyGuard.add(new VarInsnNode(Opcodes.ALOAD, 4));
        skyGuard.add(new JumpInsnNode(Opcodes.IFNONNULL, skyOk));
        skyGuard.add(new InsnNode(Opcodes.RETURN));
        skyGuard.add(skyOk);
        skyGuard.add(new FrameNode(Opcodes.F_FULL, 5,
                new Object[]{RP_OWNER, ASIB_OWNER, GPUBUF_OWNER, GPUSLICE_OWNER, TH_OWNER},
                0, new Object[0]));
        skyboxM.instructions.insert(skyStore, skyGuard);

        // 1g. Guard tex == null in drawCelestial right after `astore 11` (popping Matrix4fStack in local 7!)
        InsnList celGuard = new InsnList();
        LabelNode celOk = new LabelNode();
        celGuard.add(new VarInsnNode(Opcodes.ALOAD, 11));
        celGuard.add(new JumpInsnNode(Opcodes.IFNONNULL, celOk));
        celGuard.add(new VarInsnNode(Opcodes.ALOAD, 7));
        celGuard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MATSTACK_OWNER, "popMatrix",
                "()L" + MATSTACK_OWNER + ";", false));
        celGuard.add(new InsnNode(Opcodes.POP));
        celGuard.add(new InsnNode(Opcodes.RETURN));
        celGuard.add(celOk);
        celGuard.add(new FrameNode(Opcodes.F_FULL, 12,
                new Object[]{
                        RP_OWNER, GPUBUF_OWNER, ID_OWNER, POSESTACK_OWNER,
                        Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.INTEGER,
                        MATSTACK_OWNER, GPUSLICE_OWNER, ASIB_OWNER, GPUBUF_OWNER, TH_OWNER
                },
                0, new Object[0]));
        celM.instructions.insert(celStore, celGuard);

        writeClassPreserveFrames(inDir, outDir, SKY_REL, cn);
        return 1;
    }

    private static VarInsnNode findTexStore(MethodNode mn, int expectedLocal) {
        VarInsnNode found = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(SKY_OWNER)
                    && mi.name.equals("tex")
                    && mi.desc.equals("(L" + ID_OWNER + ";)L" + TH_OWNER + ";")) {
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == expectedLocal) {
                    if (found != null) {
                        return null;
                    }
                    found = vi;
                }
            }
        }
        return found;
    }

    // =========================================================================
    // 2. WeatherMixin.macabre$bloodRain
    // =========================================================================
    private static int patchWeatherMixin(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(inDir, WEATHER_REL);
        MethodNode mn = findMethod(cn, "macabre$bloodRain", "(L" + TH_OWNER + ";)L" + TH_OWNER + ";");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: WeatherMixin missing macabre$bloodRain");
            System.exit(RC_PRECOND_FAIL);
        }

        MethodInsnNode rawCall = null;
        int patchedCalls = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi.owner.equals(TM_OWNER)
                        && mi.name.equals("getTexture")
                        && mi.desc.equals("(L" + ID_OWNER + ";)L" + TH_OWNER + ";")) {
                    rawCall = mi;
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals(SKY_OWNER)
                        && mi.name.equals(SAFE_RAIN_NAME)
                        && mi.desc.equals(SAFE_RAIN_DESC)) {
                    patchedCalls++;
                }
            }
        }

        if (rawCall == null && patchedCalls == 1) {
            return 0;
        }
        if (patchedCalls > 0 || rawCall == null) {
            System.err.println("PRECOND_FAIL: WeatherMixin.macabre$bloodRain getTexture mismatch");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            return 1;
        }

        mn.instructions.insertBefore(rawCall, new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.set(rawCall,
                new MethodInsnNode(Opcodes.INVOKESTATIC, SKY_OWNER, SAFE_RAIN_NAME, SAFE_RAIN_DESC, false));

        writeClassPreserveFrames(inDir, outDir, WEATHER_REL, cn);
        return 1;
    }
}
'''


def find_java_tool(name: str) -> str:
    exe = f"{name}.exe" if os.name == "nt" else name
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = pathlib.Path(java_home) / "bin" / exe
        if cand.is_file():
            return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not find {name} via JAVA_HOME or PATH")


def find_asm_classpath(explicit_dir: str | None) -> str:
    candidates: list[pathlib.Path] = []
    if explicit_dir:
        candidates.append(pathlib.Path(explicit_dir))
    env_dir = os.environ.get("ASM_DIR")
    if env_dir:
        candidates.append(pathlib.Path(env_dir))
    if os.name == "nt":
        candidates.append(pathlib.Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm")
    else:
        candidates.append(pathlib.Path("/usr/share/java"))

    for base in candidates:
        if not base.exists():
            continue
        asm_jar = None
        tree_jar = None
        for p in sorted(base.rglob("*.jar")):
            n = p.name.lower()
            if n.startswith("asm-9") and "tree" not in n and "util" not in n and "commons" not in n and "analysis" not in n:
                asm_jar = p
            elif n.startswith("asm-tree-9"):
                tree_jar = p
        if asm_jar and tree_jar:
            return os.pathsep.join([str(asm_jar), str(tree_jar)])
    raise FileNotFoundError("Could not locate OW2 ASM 9.x (asm-9*.jar and asm-tree-9*.jar); pass --asm-dir")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar_deterministic(src_jar: pathlib.Path, out_jar: pathlib.Path, replacements: dict[str, bytes]) -> None:
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            if name in replacements:
                data = replacements[name]
                compress_type = zipfile.ZIP_DEFLATED
            else:
                data = zin.read(name)
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    compress_type = zipfile.ZIP_STORED
                else:
                    compress_type = info.compress_type
            entries[name] = (data, compress_type)

    tmp_jar = out_jar.with_suffix(out_jar.suffix + ".tmp")
    with zipfile.ZipFile(tmp_jar, "w") as zout:
        for name in sorted(entries.keys()):
            data, compress_type = entries[name]
            zi = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
            zi.compress_type = compress_type
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, data, compress_type=compress_type)
    os.replace(tmp_jar, out_jar)


def compile_java_patcher(work_dir: pathlib.Path, asm_cp: str) -> pathlib.Path:
    java_src = work_dir / "V21MacabreSkyPatcher.java"
    java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    classes_dir = work_dir / "classes"
    classes_dir.mkdir(parents=True, exist_ok=True)
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(classes_dir), str(java_src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        raise RuntimeError(f"javac failed with rc={proc.returncode}")
    return classes_dir


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Patch macabre-26.4.jar MacabreSkyRenderer & WeatherMixin Vulkan texture upload safety.")
    ap.add_argument("jar", type=pathlib.Path, help="Path to macabre-26.4.jar")
    ap.add_argument("--check", action="store_true", help="Check only (rc=0 already patched, rc=1 needs patch, rc=2 precondition fail)")
    ap.add_argument("--output", type=pathlib.Path, default=None, help="Output JAR path (defaults to in-place)")
    ap.add_argument("--asm-dir", type=str, default=None, help="Directory containing OW2 ASM 9.x JARs")
    args = ap.parse_args(argv)

    src_jar = args.jar.resolve()
    if not src_jar.is_file():
        sys.stderr.write(f"PRECOND_FAIL: missing JAR {src_jar}\n")
        return 2
    out_jar = args.output.resolve() if args.output else src_jar

    asm_cp = find_asm_classpath(args.asm_dir)
    java_exe = find_java_tool("java")

    with tempfile.TemporaryDirectory(prefix="v21_macabre_sky_") as td:
        work = pathlib.Path(td)
        classes_dir = compile_java_patcher(work, asm_cp)
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        with zipfile.ZipFile(src_jar, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    sys.stderr.write(f"PRECOND_FAIL: missing class {rel}\n")
                    return 2
                dest = in_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(rel))

        mode = "check" if args.check else "apply"
        cp = os.pathsep.join([str(classes_dir), asm_cp])
        proc = subprocess.run(
            [java_exe, "-cp", cp, "V21MacabreSkyPatcher", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        if proc.returncode != 0:
            return proc.returncode

        if args.check:
            return 0

        replacements: dict[str, bytes] = {}
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            replacements[rel] = p.read_bytes()

        if replacements:
            rewrite_jar_deterministic(src_jar, out_jar, replacements)
            print(f"PATCHED {len(replacements)} classes -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")
        else:
            if out_jar != src_jar:
                shutil.copy2(src_jar, out_jar)
            print(f"ALREADY_PATCHED -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
