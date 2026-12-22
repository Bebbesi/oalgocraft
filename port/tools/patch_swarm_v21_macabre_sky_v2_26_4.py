#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher (v2) for macabre-26.4.jar
Vulkan/RenderPearl render-pass texture upload safety.

Fixes the live MC 26.4 RenderPearl/Vulkan client crash when entering
`macabre:the_pit` or `macabre:limbo` (`crash-2026-12-22_23.17.19-client.txt`):
  Description: Uploading texture
  java.lang.IllegalStateException: Close the existing render pass before performing additional commands
    at com.mojang.renderpearl.frontend.FrontendCommandEncoder.writeToTexture(FrontendCommandEncoder.java:300)
    at net.minecraft.client.renderer.texture.TextureManager$Entry.loadCurrentTexture(TextureManager.java:133)
    at net.minecraft.client.renderer.texture.TextureManager.getTexture(TextureManager.java:62)
    at com.curseforge.macabrefix.client.MacabreSkyRenderer.tex(MacabreSkyRenderer.java)
    at com.curseforge.macabrefix.client.MacabreSkyRenderer.renderSkybox(MacabreSkyRenderer.java:71)

Why PR #281 missed this crash (two root causes):
1. `TextureManager$Entry.loadCurrentTexture` catches `Throwable` and rethrows
   `net.minecraft.ReportedException` (which does NOT extend `IllegalStateException`),
   so PR #281's `catch (IllegalStateException)` never caught it.
2. `Minecraft.getInstance().execute(Runnable)` runs synchronously on the render
   thread (`!scheduleExecutables()` when `isSameThread()`), so preloading via
   `execute(...)` ran immediately inside the open RenderPass instead of deferring
   to the main-loop `pendingRunnables` queue (`Minecraft.schedule(Runnable)`).

Fix (ClassWriter.COMPUTE_MAXS + explicit FrameNodes only; ZERO COMPUTE_FRAMES;
preserves all PR #281 and PR #286 hooks intact):
On `com/curseforge/macabrefix/client/MacabreSkyRenderer`:
1. Adds `private static volatile boolean oalgo$preloaded`.
2. Updates `oalgo$schedulePreload()` to defer via `Minecraft.schedule(Runnable)`
   (never synchronous `execute(Runnable)`), queuing `oalgo$preloadAllTextures()`
   to run between frames outside any active RenderPass.
3. Updates `oalgo$preloadAllTextures()` to set `oalgo$preloaded = true` only
   after all 4 textures (`SKYBOX_TEX`, `SUN_TEX`, `MOON_TEX`, `bloodrain.png`)
   upload cleanly (and resets `oalgo$preloaded = false` on any `Throwable`).
4. Gates `tex(Identifier)` and `oalgo$safeBloodRainTex(...)` behind
   `oalgo$preloaded`: before preload completes, NEVER calls
   `TextureManager.getTexture(...)` inside a RenderPass — schedules preload and
   returns `null` / vanilla fallback for that single frame. Also catches
   `RuntimeException` (covering both `ReportedException` and
   `IllegalStateException`, e.g. after F3+T resource reloads) to reset
   `oalgo$preloaded = false` and re-schedule preload automatically.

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
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21MacabreSkyV2Patcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String SKY_REL = "com/curseforge/macabrefix/client/MacabreSkyRenderer.class";
    static final String SKY_OWNER = "com/curseforge/macabrefix/client/MacabreSkyRenderer";

    static final String MC_OWNER = "net/minecraft/client/Minecraft";
    static final String TM_OWNER = "net/minecraft/client/renderer/texture/TextureManager";
    static final String TH_OWNER = "net/minecraft/client/renderer/texture/TextureHandle";
    static final String ID_OWNER = "net/minecraft/resources/Identifier";

    static final String PRELOAD_QUEUED_FIELD = "oalgo$preloadQueued";
    static final String PRELOADED_FIELD = "oalgo$preloaded";
    static final String PRELOAD_RUN = "oalgo$preloadAllTextures";
    static final String PRELOAD_SCHED = "oalgo$schedulePreload";
    static final String SAFE_RAIN_NAME = "oalgo$safeBloodRainTex";
    static final String SAFE_RAIN_DESC = "(L" + TM_OWNER + ";L" + ID_OWNER + ";L" + TH_OWNER + ";)L" + TH_OWNER + ";";
    static final String TEX_DESC = "(L" + ID_OWNER + ";)L" + TH_OWNER + ";";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: V21MacabreSkyV2Patcher <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int pending = patchSkyRendererV2(inDir, outDir, checkOnly);

        System.out.println("CLASS_PENDING=" + pending);
        if (checkOnly && pending > 0) {
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    private static ClassNode readClass(Path dir, String rel) throws Exception {
        Path p = dir.resolve(rel);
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

    private static boolean hasMethodCall(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == opcode
                    && mi.owner.equals(owner)
                    && mi.name.equals(name)
                    && mi.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasFieldInsn(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == opcode
                    && fi.owner.equals(owner)
                    && fi.name.equals(name)
                    && fi.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasCatchType(MethodNode mn, String catchType) {
        if (mn.tryCatchBlocks == null) return false;
        for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
            if (catchType.equals(tcb.type)) {
                return true;
            }
        }
        return false;
    }

    private static void clearBody(MethodNode mn) {
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
    }

    private static int patchSkyRendererV2(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(inDir, SKY_REL);
        if (!SKY_OWNER.equals(cn.name)) {
            System.err.println("PRECOND_FAIL: unexpected owner " + cn.name);
            System.exit(RC_PRECOND_FAIL);
        }

        // Precondition: PR #281 scaffolding must be present
        MethodNode texM = findMethod(cn, "tex", TEX_DESC);
        MethodNode schedM = findMethod(cn, PRELOAD_SCHED, "()V");
        MethodNode runM = findMethod(cn, PRELOAD_RUN, "()V");
        MethodNode rainM = findMethod(cn, SAFE_RAIN_NAME, SAFE_RAIN_DESC);
        if (!hasField(cn, PRELOAD_QUEUED_FIELD) || texM == null || schedM == null || runM == null || rainM == null) {
            System.err.println("PRECOND_FAIL: PR #281 scaffolding missing on MacabreSkyRenderer");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean hasPreloadedField = hasField(cn, PRELOADED_FIELD);
        boolean schedUsesSchedule = hasMethodCall(schedM, Opcodes.INVOKEVIRTUAL, MC_OWNER, "schedule", "(Ljava/lang/Runnable;)V");
        boolean runSetsPreloaded = hasFieldInsn(runM, Opcodes.PUTSTATIC, SKY_OWNER, PRELOADED_FIELD, "Z");
        boolean texGated = hasFieldInsn(texM, Opcodes.GETSTATIC, SKY_OWNER, PRELOADED_FIELD, "Z")
                && hasCatchType(texM, "java/lang/RuntimeException");
        boolean rainGated = hasFieldInsn(rainM, Opcodes.GETSTATIC, SKY_OWNER, PRELOADED_FIELD, "Z")
                && hasCatchType(rainM, "java/lang/RuntimeException");

        if (hasPreloadedField && schedUsesSchedule && runSetsPreloaded && texGated && rainGated) {
            return 0;
        }

        if (hasPreloadedField || schedUsesSchedule || runSetsPreloaded || texGated || rainGated) {
            System.err.println("PRECOND_FAIL: MacabreSkyRenderer partially patched for v2");
            System.exit(RC_PRECOND_FAIL);
        }

        // Verify exact PR #281 v1 precondition state before upgrading to v2
        if (!hasMethodCall(schedM, Opcodes.INVOKEVIRTUAL, MC_OWNER, "execute", "(Ljava/lang/Runnable;)V")
                || !hasCatchType(texM, "java/lang/IllegalStateException")
                || !hasCatchType(rainM, "java/lang/IllegalStateException")) {
            System.err.println("PRECOND_FAIL: MacabreSkyRenderer does not match expected PR #281 v1 state");
            System.exit(RC_PRECOND_FAIL);
        }

        if (checkOnly) {
            return 1;
        }

        // 1. Add private static volatile boolean oalgo$preloaded
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
                PRELOADED_FIELD, "Z", null, null));

        // 2. Rewrite oalgo$schedulePreload(): use Minecraft.schedule(Runnable) (deferred to pendingRunnables!)
        clearBody(schedM);
        InsnList si = schedM.instructions;
        LabelNode schedEnd = new LabelNode();
        Handle lmf = new Handle(
                Opcodes.H_INVOKESTATIC,
                "java/lang/invoke/LambdaMetafactory",
                "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                        + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;"
                        + "Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
                false);
        Handle targetRun = new Handle(Opcodes.H_INVOKESTATIC, SKY_OWNER, PRELOAD_RUN, "()V", false);
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_OWNER, PRELOAD_QUEUED_FIELD, "Z"));
        si.add(new JumpInsnNode(Opcodes.IFNE, schedEnd));
        si.add(new InsnNode(Opcodes.ICONST_1));
        si.add(new FieldInsnNode(Opcodes.PUTSTATIC, SKY_OWNER, PRELOAD_QUEUED_FIELD, "Z"));
        si.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC_OWNER, "getInstance", "()L" + MC_OWNER + ";", false));
        si.add(new InvokeDynamicInsnNode(
                "run", "()Ljava/lang/Runnable;", lmf,
                Type.getMethodType("()V"), targetRun, Type.getMethodType("()V")));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC_OWNER, "schedule", "(Ljava/lang/Runnable;)V", false));
        si.add(schedEnd);
        si.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        si.add(new InsnNode(Opcodes.RETURN));

        // 3. Rewrite oalgo$preloadAllTextures(): mark oalgo$preloaded = true only after all 4 textures upload cleanly
        clearBody(runM);
        InsnList pi = runM.instructions;
        LabelNode pTryStart = new LabelNode();
        LabelNode pTryEnd = new LabelNode();
        LabelNode pCatch = new LabelNode();
        LabelNode pDone = new LabelNode();
        runM.tryCatchBlocks.add(new TryCatchBlockNode(pTryStart, pTryEnd, pCatch, "java/lang/Throwable"));
        pi.add(new InsnNode(Opcodes.ICONST_0));
        pi.add(new FieldInsnNode(Opcodes.PUTSTATIC, SKY_OWNER, PRELOAD_QUEUED_FIELD, "Z"));
        pi.add(pTryStart);
        pi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC_OWNER, "getInstance", "()L" + MC_OWNER + ";", false));
        pi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC_OWNER, "getTextureManager", "()L" + TM_OWNER + ";", false));
        pi.add(new VarInsnNode(Opcodes.ASTORE, 0));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pi.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_OWNER, "SKYBOX_TEX", "L" + ID_OWNER + ";"));
        pi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TM_OWNER, "getTexture", TEX_DESC, false));
        pi.add(new InsnNode(Opcodes.POP));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pi.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_OWNER, "SUN_TEX", "L" + ID_OWNER + ";"));
        pi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TM_OWNER, "getTexture", TEX_DESC, false));
        pi.add(new InsnNode(Opcodes.POP));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pi.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_OWNER, "MOON_TEX", "L" + ID_OWNER + ";"));
        pi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TM_OWNER, "getTexture", TEX_DESC, false));
        pi.add(new InsnNode(Opcodes.POP));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pi.add(new LdcInsnNode("macabre:textures/bloodrain.png"));
        pi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ID_OWNER, "parse", "(Ljava/lang/String;)L" + ID_OWNER + ";", false));
        pi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TM_OWNER, "getTexture", TEX_DESC, false));
        pi.add(new InsnNode(Opcodes.POP));
        pi.add(new InsnNode(Opcodes.ICONST_1));
        pi.add(new FieldInsnNode(Opcodes.PUTSTATIC, SKY_OWNER, PRELOADED_FIELD, "Z"));
        pi.add(pTryEnd);
        pi.add(new JumpInsnNode(Opcodes.GOTO, pDone));
        pi.add(pCatch);
        pi.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
        pi.add(new InsnNode(Opcodes.POP));
        pi.add(new InsnNode(Opcodes.ICONST_0));
        pi.add(new FieldInsnNode(Opcodes.PUTSTATIC, SKY_OWNER, PRELOADED_FIELD, "Z"));
        pi.add(pDone);
        pi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        pi.add(new InsnNode(Opcodes.RETURN));

        // 4. Rewrite tex(Identifier): gate on oalgo$preloaded + catch RuntimeException (ReportedException & ISE)
        clearBody(texM);
        InsnList ti = texM.instructions;
        LabelNode tReady = new LabelNode();
        LabelNode tTryStart = new LabelNode();
        LabelNode tTryEnd = new LabelNode();
        LabelNode tCatch = new LabelNode();
        texM.tryCatchBlocks.add(new TryCatchBlockNode(tTryStart, tTryEnd, tCatch, "java/lang/RuntimeException"));
        ti.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_OWNER, PRELOADED_FIELD, "Z"));
        ti.add(new JumpInsnNode(Opcodes.IFNE, tReady));
        ti.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SKY_OWNER, PRELOAD_SCHED, "()V", false));
        ti.add(new InsnNode(Opcodes.ACONST_NULL));
        ti.add(new InsnNode(Opcodes.ARETURN));
        ti.add(tReady);
        ti.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        ti.add(tTryStart);
        ti.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC_OWNER, "getInstance", "()L" + MC_OWNER + ";", false));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC_OWNER, "getTextureManager", "()L" + TM_OWNER + ";", false));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TM_OWNER, "getTexture", TEX_DESC, false));
        ti.add(tTryEnd);
        ti.add(new InsnNode(Opcodes.ARETURN));
        ti.add(tCatch);
        ti.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/RuntimeException"}));
        ti.add(new InsnNode(Opcodes.POP));
        ti.add(new InsnNode(Opcodes.ICONST_0));
        ti.add(new FieldInsnNode(Opcodes.PUTSTATIC, SKY_OWNER, PRELOADED_FIELD, "Z"));
        ti.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SKY_OWNER, PRELOAD_SCHED, "()V", false));
        ti.add(new InsnNode(Opcodes.ACONST_NULL));
        ti.add(new InsnNode(Opcodes.ARETURN));

        // 5. Rewrite oalgo$safeBloodRainTex(...): gate on oalgo$preloaded + catch RuntimeException
        clearBody(rainM);
        InsnList ri = rainM.instructions;
        LabelNode rReady = new LabelNode();
        LabelNode rTryStart = new LabelNode();
        LabelNode rTryEnd = new LabelNode();
        LabelNode rCatch = new LabelNode();
        rainM.tryCatchBlocks.add(new TryCatchBlockNode(rTryStart, rTryEnd, rCatch, "java/lang/RuntimeException"));
        ri.add(new FieldInsnNode(Opcodes.GETSTATIC, SKY_OWNER, PRELOADED_FIELD, "Z"));
        ri.add(new JumpInsnNode(Opcodes.IFNE, rReady));
        ri.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SKY_OWNER, PRELOAD_SCHED, "()V", false));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ri.add(new InsnNode(Opcodes.ARETURN));
        ri.add(rReady);
        ri.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        ri.add(rTryStart);
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TM_OWNER, "getTexture", TEX_DESC, false));
        ri.add(rTryEnd);
        ri.add(new InsnNode(Opcodes.ARETURN));
        ri.add(rCatch);
        ri.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/RuntimeException"}));
        ri.add(new InsnNode(Opcodes.POP));
        ri.add(new InsnNode(Opcodes.ICONST_0));
        ri.add(new FieldInsnNode(Opcodes.PUTSTATIC, SKY_OWNER, PRELOADED_FIELD, "Z"));
        ri.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SKY_OWNER, PRELOAD_SCHED, "()V", false));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ri.add(new InsnNode(Opcodes.ARETURN));

        writeClassPreserveFrames(inDir, outDir, SKY_REL, cn);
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
        candidates.append(pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    else:
        candidates.append(pathlib.Path("/usr/share/java"))

    for base in candidates:
        if not base.exists():
            continue
        asm_jar = None
        tree_jar = None
        for p in sorted(base.rglob("*.jar")):
            n = p.name.lower()
            if (
                n.startswith("asm-9")
                and "tree" not in n
                and "util" not in n
                and "commons" not in n
                and "analysis" not in n
                and "sources" not in n
                and "javadoc" not in n
            ):
                asm_jar = p
            elif n.startswith("asm-tree-9") and "sources" not in n and "javadoc" not in n:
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

    out_jar.parent.mkdir(parents=True, exist_ok=True)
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
    java_src = work_dir / "V21MacabreSkyV2Patcher.java"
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
    ap = argparse.ArgumentParser(
        description="Patch macabre-26.4.jar MacabreSkyRenderer preload gate & Minecraft.schedule deferral (v2)."
    )
    ap.add_argument("jar", type=pathlib.Path, help="Path to macabre-26.4.jar")
    ap.add_argument(
        "--check",
        action="store_true",
        help="Check only (rc=0 already patched, rc=1 needs patch, rc=2 precondition fail)",
    )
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

    with tempfile.TemporaryDirectory(prefix="v21_macabre_sky_v2_") as td:
        work = pathlib.Path(td)
        classes_dir = compile_java_patcher(work, asm_cp)
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        with zipfile.ZipFile(src_jar, "r") as zf:
            present = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel in present:
                    dest = in_dir / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(zf.read(rel))

        mode = "check" if args.check else "apply"
        cp = os.pathsep.join([str(classes_dir), asm_cp])
        proc = subprocess.run(
            [java_exe, "-cp", cp, "V21MacabreSkyV2Patcher", mode, str(in_dir), str(out_dir)],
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
