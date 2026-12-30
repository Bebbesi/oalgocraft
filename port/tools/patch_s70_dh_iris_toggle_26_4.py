#!/usr/bin/env python3
"""Reproducible, idempotent OW2 ASM 9.x patcher for Distant Horizons 3.4.1 + Iris 1.12.5 toggle/depth fixes.

Targets (MC 26.4 / Java 25, Vulkan-first, zero cross-JAR hard dependencies):
  1. DistantHorizons-3.4.1-26.4-fabric-neoforge.jar (2 classes):
     - com/seibel/distanthorizons/core/api/internal/ClientApi.class:
       * Add `public static void oalgo$syncIrisShadersEnabled()` querying live
         `ModAccessorInjector.INSTANCE.get(IIrisAccessor.class)` (without triggering
         `ClientApi$DelayedAccessors.<clinit>` prematurely) and synchronizing
         `ClientApi.INSTANCE.irisShadersEnabledLastFrame = iris.isShaderPackInUse()`.
     - com/seibel/distanthorizons/common/wrappers/DependencySetup.class:
       * In `lambda$clearRenderDefinitionOverrideAsync$0` and
         `lambda$trySetRenderDefinitionAsync$0`: remove the redundant pre-swap
         `DhApi$Delayed.renderProxy.clearRenderDataCache()` call (preserving the
         post-swap clear after `OverrideInjector.bind` and all exception-table
         start labels) and invoke `ClientApi.oalgo$syncIrisShadersEnabled()` right
         after the post-swap clear so `ClientApi.renderLodLayer` does not trigger
         a duplicate 3rd clear on the same/next frame (6x -> 2x across OFF<->ON,
         i.e. 1 clean clear per toggle direction).

  2. iris-neoforge-1.12.5+mc26.4.1.jar (2 classes):
     - net/irisshaders/iris/targets/RenderFramebuffer.class:
       * Add `private boolean oalgo$dhDepth` plus `oalgo$isDhDepth()` /
         `oalgo$setDhDepth(boolean)` accessors.
     - net/irisshaders/iris/targets/RenderTargets.class:
       * In `createDHFramebuffer(ImmutableSet, int[])`: mark every returned DH
         framebuffer via `oalgo$setDhDepth(true)`.
       * In `resizeIfNeeded(...)`: skip `framebuffer.addDepthAttachment(newDepthTextureId)`
         when `framebuffer.oalgo$isDhDepth()` is true so same-size `depthBufferVersion`
         changes never overwrite DH's `DH depth` attachment with Minecraft's main
         depth texture (`DHCompatInternal.resizeDepth()` owns DH depth resizing).

ASM invariants:
  - `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (no automatic frame recomputation).
  - Explicit `FrameNode`s on all new branches; existing frames preserved untouched.
  - Binary duplicate `(name, desc)` field/method check, `major <= 69`, `CheckClassAdapter` + `BasicVerifier`.
  - Strips `.SF/.RSA/.DSA/.EC`, preserves `ZIP_STORED` on directories and `META-INF/jarjar/*.jar`.
  - Deterministic ZIP timestamps (`1980-01-01 00:00:00`), sorted entries, atomic replace.

Usage:
  py -3.14 port/tools/patch_s70_dh_iris_toggle_26_4.py --check <jar-or-dir>
  py -3.14 port/tools/patch_s70_dh_iris_toggle_26_4.py --apply <jar-or-dir>

Exit codes:
  0  patched / already up to date
  1  pending changes (--check)
  2  error / missing target / invalid jar
"""

from __future__ import annotations

import argparse
import pathlib
import subprocess
import sys
import tempfile
import zipfile

from jar_tools import (
    atomic_replace,
    find_asm_jars,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

ZIP_DT = (1980, 1, 1, 0, 0, 0)
IRIS_PREFIX = "iris-neoforge-"
DH_PREFIX = "DistantHorizons-"

DH_CLASSES: tuple[str, ...] = (
    "com/seibel/distanthorizons/core/api/internal/ClientApi.class",
    "com/seibel/distanthorizons/common/wrappers/DependencySetup.class",
)

IRIS_CLASSES: tuple[str, ...] = (
    "net/irisshaders/iris/targets/RenderFramebuffer.class",
    "net/irisshaders/iris/targets/RenderTargets.class",
)

JAVA_PATCHER_SOURCE = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class S70DhIrisTogglePatcher implements Opcodes {
    private static final String MARKER = "oalgo$s70DhIrisToggleV1";

    private static final String CLIENT_API = "com/seibel/distanthorizons/core/api/internal/ClientApi";
    private static final String CLIENT_API_DESC = "L" + CLIENT_API + ";";
    private static final String DEP_SETUP = "com/seibel/distanthorizons/common/wrappers/DependencySetup";
    private static final String MOD_INJ = "com/seibel/distanthorizons/core/dependencyInjection/ModAccessorInjector";
    private static final String IBINDABLE = "com/seibel/distanthorizons/coreapi/interfaces/dependencyInjection/IBindable";
    private static final String IIRIS = "com/seibel/distanthorizons/core/wrapperInterfaces/modAccessor/IIrisAccessor";
    private static final String DH_API_DELAYED = "com/seibel/distanthorizons/api/DhApi$Delayed";
    private static final String RENDER_PROXY_IF = "com/seibel/distanthorizons/api/interfaces/render/IDhApiRenderProxy";
    private static final String OVERRIDE_INJ = "com/seibel/distanthorizons/coreapi/DependencyInjection/OverrideInjector";
    private static final String SYNC_IRIS_METHOD = "oalgo$syncIrisShadersEnabled";

    private static final String RFB = "net/irisshaders/iris/targets/RenderFramebuffer";
    private static final String RFB_DESC = "L" + RFB + ";";
    private static final String RTS = "net/irisshaders/iris/targets/RenderTargets";
    private static final String GPU_TEX = "com/mojang/renderpearl/api/textures/GpuTexture";
    private static final String DH_DEPTH_FIELD = "oalgo$dhDepth";
    private static final String IS_DH_DEPTH = "oalgo$isDhDepth";
    private static final String SET_DH_DEPTH = "oalgo$setDhDepth";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: S70DhIrisTogglePatcher <dh|iris> <check|apply> <extractDir>");
            System.exit(2);
        }
        String suite = args[0];
        boolean apply = "apply".equals(args[1]);
        if (!apply && !"check".equals(args[1])) {
            System.err.println("Unknown mode: " + args[1]);
            System.exit(2);
        }
        Path dir = Path.of(args[2]);
        int pending = 0;

        if ("dh".equals(suite)) {
            pending += patchClientApi(dir, apply);
            pending += patchDependencySetup(dir, apply);
        } else if ("iris".equals(suite)) {
            pending += patchRenderFramebuffer(dir, apply);
            pending += patchRenderTargets(dir, apply);
        } else {
            System.err.println("Unknown suite: " + suite);
            System.exit(2);
        }

        if (!apply) {
            System.out.println("CHECK_PENDING=" + pending);
            System.exit(pending == 0 ? 0 : 1);
        }
        System.out.println("APPLIED=" + pending);
    }

    private static byte[] readBytes(Path path) throws Exception {
        return Files.readAllBytes(path);
    }

    private static ClassNode parseClass(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        return cn;
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name) && f.desc.equals(desc)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) {
                return m;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + (desc == null ? "" : desc));
    }

    private static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER, "Z")) {
            cn.fields.add(new FieldNode(
                ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                MARKER, "Z", null, Integer.valueOf(1)));
        }
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn == null ? null : insn.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static void verifyAndWrite(Path path, byte[] origRaw, ClassNode cn) throws Exception {
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            String key = f.name + ":" + f.desc;
            if (!fields.add(key)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + key);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            String key = m.name + m.desc;
            if (!methods.add(key)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + key);
            }
        }
        if (cn.version > 69) {
            throw new IllegalStateException("Class major > 69 in " + cn.name + ": " + cn.version);
        }
        // HARD INVARIANT: ClassWriter(cr, COMPUTE_MAXS) ONLY (no automatic frame recomputation)
        ClassReader cr = new ClassReader(origRaw);
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), 0);
        for (MethodNode m : vcn.methods) {
            if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(vcn.name, m);
            } catch (Throwable t) {
                StringWriter sw = new StringWriter();
                t.printStackTrace(new PrintWriter(sw));
                throw new IllegalStateException(
                    "BasicVerifier failed on " + vcn.name + "." + m.name + m.desc + ":\n" + sw, t);
            }
        }
        Files.write(path, out);
    }

    // =========================================================================
    // DH 1: ClientApi.oalgo$syncIrisShadersEnabled()
    // =========================================================================
    private static int patchClientApi(Path dir, boolean apply) throws Exception {
        Path p = dir.resolve(CLIENT_API + ".class");
        byte[] orig = readBytes(p);
        ClassNode cn = parseClass(orig);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        if (!hasField(cn, "irisShadersEnabledLastFrame", "Z")) {
            throw new IllegalStateException("ClientApi missing field irisShadersEnabledLastFrame:Z");
        }
        if (!hasField(cn, "INSTANCE", CLIENT_API_DESC)) {
            throw new IllegalStateException("ClientApi missing field INSTANCE:" + CLIENT_API_DESC);
        }
        if (!hasMethod(cn, SYNC_IRIS_METHOD, "()V")) {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, SYNC_IRIS_METHOD, "()V", null, null);
            InsnList il = m.instructions;
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lEnd = new LabelNode();
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/IllegalStateException"));

            il.add(lTryStart);
            // IIrisAccessor iris = (IIrisAccessor) ModAccessorInjector.INSTANCE.get(IIrisAccessor.class);
            il.add(new FieldInsnNode(GETSTATIC, MOD_INJ, "INSTANCE", "L" + MOD_INJ + ";"));
            il.add(new LdcInsnNode(Type.getObjectType(IIRIS)));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, MOD_INJ, "get",
                "(Ljava/lang/Class;)L" + IBINDABLE + ";", false));
            il.add(new org.objectweb.asm.tree.TypeInsnNode(CHECKCAST, IIRIS));
            il.add(new VarInsnNode(ASTORE, 0));
            // if (iris == null) return;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lEnd));
            // ClientApi inst = ClientApi.INSTANCE;
            il.add(new FieldInsnNode(GETSTATIC, CLIENT_API, "INSTANCE", CLIENT_API_DESC));
            il.add(new VarInsnNode(ASTORE, 1));
            // if (inst == null) return;
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lEnd));
            // inst.irisShadersEnabledLastFrame = iris.isShaderPackInUse();
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, IIRIS, "isShaderPackInUse", "()Z", true));
            il.add(new FieldInsnNode(PUTFIELD, CLIENT_API, "irisShadersEnabledLastFrame", "Z"));
            il.add(lTryEnd);
            il.add(new JumpInsnNode(GOTO, lEnd));
            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 0, new Object[0], 1, new Object[]{"java/lang/IllegalStateException"}));
            il.add(new InsnNode(POP));
            il.add(lEnd);
            il.add(new FrameNode(F_FULL, 0, new Object[0], 0, new Object[0]));
            il.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }

        addMarker(cn);
        verifyAndWrite(p, orig, cn);
        return 1;
    }

    // =========================================================================
    // DH 2: DependencySetup (drop pre-swap clearRenderDataCache + sync Iris state)
    // =========================================================================
    private static int patchDependencySetup(Path dir, boolean apply) throws Exception {
        Path p = dir.resolve(DEP_SETUP + ".class");
        byte[] orig = readBytes(p);
        ClassNode cn = parseClass(orig);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        MethodNode mClear = findMethod(cn, "lambda$clearRenderDefinitionOverrideAsync$0", null);
        MethodNode mSet = findMethod(cn, "lambda$trySetRenderDefinitionAsync$0", null);

        patchDependencyLambda(mClear);
        patchDependencyLambda(mSet);

        addMarker(cn);
        verifyAndWrite(p, orig, cn);
        return 1;
    }

    private static void patchDependencyLambda(MethodNode m) {
        List<AbstractInsnNode[]> clears = new ArrayList<>();
        int overrideBindIdx = -1;
        int idx = 0;
        List<Integer> clearIndices = new ArrayList<>();

        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext(), idx++) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                && mi.owner.equals(OVERRIDE_INJ) && mi.name.equals("bind")) {
                overrideBindIdx = idx;
            }
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                && fi.owner.equals(DH_API_DELAYED) && fi.name.equals("renderProxy")
                && fi.desc.equals("L" + RENDER_PROXY_IF + ";")) {
                AbstractInsnNode n1 = nextReal(fi);
                if (n1 instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEINTERFACE
                    && mi.owner.equals(RENDER_PROXY_IF) && mi.name.equals("clearRenderDataCache")
                    && mi.desc.equals("()Lcom/seibel/distanthorizons/api/objects/DhApiResult;")) {
                    AbstractInsnNode n2 = nextReal(mi);
                    if (n2 != null && n2.getOpcode() == POP) {
                        clears.add(new AbstractInsnNode[]{fi, mi, n2});
                        clearIndices.add(idx);
                    }
                }
            }
        }
        if (clears.size() != 2) {
            throw new IllegalStateException(
                "DependencySetup." + m.name + ": expected 2 clearRenderDataCache() sequences, found " + clears.size());
        }
        if (overrideBindIdx < 0 || !(clearIndices.get(0) < overrideBindIdx && overrideBindIdx < clearIndices.get(1))) {
            throw new IllegalStateException(
                "DependencySetup." + m.name + ": unexpected clear order relative to OverrideInjector.bind: clears="
                + clearIndices + " bind=" + overrideBindIdx);
        }

        // Remove ONLY the 3 real instructions of the pre-swap clear (preserve leading LabelNode for TryCatchBlockNode.start)
        AbstractInsnNode[] pre = clears.get(0);
        m.instructions.remove(pre[0]);
        m.instructions.remove(pre[1]);
        m.instructions.remove(pre[2]);

        // After the post-swap clear POP, sync ClientApi.irisShadersEnabledLastFrame
        AbstractInsnNode[] post = clears.get(1);
        m.instructions.insert(post[2],
            new MethodInsnNode(INVOKESTATIC, CLIENT_API, SYNC_IRIS_METHOD, "()V", false));
    }

    // =========================================================================
    // IRIS 1: RenderFramebuffer (oalgo$dhDepth flag + accessors)
    // =========================================================================
    private static int patchRenderFramebuffer(Path dir, boolean apply) throws Exception {
        Path p = dir.resolve(RFB + ".class");
        byte[] orig = readBytes(p);
        ClassNode cn = parseClass(orig);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        if (!hasField(cn, DH_DEPTH_FIELD, "Z")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE, DH_DEPTH_FIELD, "Z", null, null));
        }
        if (!hasMethod(cn, IS_DH_DEPTH, "()Z")) {
            MethodNode getter = new MethodNode(ACC_PUBLIC, IS_DH_DEPTH, "()Z", null, null);
            getter.instructions.add(new VarInsnNode(ALOAD, 0));
            getter.instructions.add(new FieldInsnNode(GETFIELD, RFB, DH_DEPTH_FIELD, "Z"));
            getter.instructions.add(new InsnNode(IRETURN));
            cn.methods.add(getter);
        }
        if (!hasMethod(cn, SET_DH_DEPTH, "(Z)V")) {
            MethodNode setter = new MethodNode(ACC_PUBLIC, SET_DH_DEPTH, "(Z)V", null, null);
            setter.instructions.add(new VarInsnNode(ALOAD, 0));
            setter.instructions.add(new VarInsnNode(ILOAD, 1));
            setter.instructions.add(new FieldInsnNode(PUTFIELD, RFB, DH_DEPTH_FIELD, "Z"));
            setter.instructions.add(new InsnNode(RETURN));
            cn.methods.add(setter);
        }

        addMarker(cn);
        verifyAndWrite(p, orig, cn);
        return 1;
    }

    // =========================================================================
    // IRIS 2: RenderTargets (mark DH framebuffers + skip DH depth overwrite in resizeIfNeeded)
    // =========================================================================
    private static int patchRenderTargets(Path dir, boolean apply) throws Exception {
        Path p = dir.resolve(RTS + ".class");
        byte[] orig = readBytes(p);
        ClassNode cn = parseClass(orig);
        if (hasField(cn, MARKER, "Z")) return 0;
        if (!apply) return 1;

        // 1. Mark every RenderFramebuffer returned by createDHFramebuffer(ImmutableSet, int[])
        MethodNode createDh = findMethod(
            cn,
            "createDHFramebuffer",
            "(Lcom/google/common/collect/ImmutableSet;[I)" + RFB_DESC);
        List<AbstractInsnNode> areturns = new ArrayList<>();
        for (AbstractInsnNode insn = createDh.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == ARETURN) {
                areturns.add(insn);
            }
        }
        if (areturns.size() != 2) {
            throw new IllegalStateException(
                "RenderTargets.createDHFramebuffer: expected 2 ARETURN instructions, found " + areturns.size());
        }
        for (AbstractInsnNode ret : areturns) {
            InsnList mark = new InsnList();
            mark.add(new InsnNode(DUP));
            mark.add(new InsnNode(ICONST_1));
            mark.add(new MethodInsnNode(INVOKEVIRTUAL, RFB, SET_DH_DEPTH, "(Z)V", false));
            createDh.instructions.insertBefore(ret, mark);
        }

        // 2. Skip DH framebuffers in resizeIfNeeded() ownedFramebuffers depth-reattachment loop
        MethodNode resize = findMethod(
            cn,
            "resizeIfNeeded",
            "(IL" + GPU_TEX + ";IILnet/irisshaders/iris/gl/texture/DepthBufferFormat;"
                + "Lnet/irisshaders/iris/shaderpack/properties/PackDirectives;)Z");
        int patchedLoops = 0;
        for (AbstractInsnNode insn = resize.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == GETFIELD
                && fi.owner.equals(RTS) && fi.name.equals("noHandDestFb") && fi.desc.equals(RFB_DESC)) {
                AbstractInsnNode n1 = nextReal(fi);
                if (n1 instanceof JumpInsnNode ji && ji.getOpcode() == IF_ACMPEQ) {
                    AbstractInsnNode n2 = nextReal(ji);
                    AbstractInsnNode n3 = nextReal(n2);
                    AbstractInsnNode n4 = nextReal(n3);
                    if (n2 instanceof VarInsnNode fbLoad && fbLoad.getOpcode() == ALOAD
                        && n3 instanceof VarInsnNode texLoad && texLoad.getOpcode() == ALOAD && texLoad.var == 2
                        && n4 instanceof MethodInsnNode addDepth && addDepth.getOpcode() == INVOKEVIRTUAL
                        && addDepth.owner.equals(RFB) && addDepth.name.equals("addDepthAttachment")
                        && addDepth.desc.equals("(L" + GPU_TEX + ";)V")) {
                        InsnList guard = new InsnList();
                        guard.add(new VarInsnNode(ALOAD, fbLoad.var));
                        guard.add(new MethodInsnNode(INVOKEVIRTUAL, RFB, IS_DH_DEPTH, "()Z", false));
                        guard.add(new JumpInsnNode(IFNE, ji.label));
                        resize.instructions.insert(ji, guard);
                        patchedLoops++;
                    }
                }
            }
        }
        if (patchedLoops != 1) {
            throw new IllegalStateException(
                "RenderTargets.resizeIfNeeded: expected 1 ownedFramebuffers depth-reattach site, found " + patchedLoops);
        }

        addMarker(cn);
        verifyAndWrite(p, orig, cn);
        return 1;
    }
}
"""


def locate_target_jars(target: pathlib.Path) -> list[tuple[str, pathlib.Path]]:
    if target.is_file():
        name = target.name
        if name.startswith(IRIS_PREFIX) and name.endswith(".jar"):
            return [("iris", target)]
        if name.startswith(DH_PREFIX) and name.endswith(".jar"):
            return [("dh", target)]
        raise ValueError(f"Unrecognized JAR target: {target}")
    if not target.is_dir():
        raise FileNotFoundError(f"Target path not found: {target}")
    found: list[tuple[str, pathlib.Path]] = []
    for p in sorted(target.glob("*.jar")):
        if p.name.startswith(IRIS_PREFIX):
            found.append(("iris", p))
        elif p.name.startswith(DH_PREFIX):
            found.append(("dh", p))
    if not found:
        raise FileNotFoundError(f"No Iris or DistantHorizons JARs found in {target}")
    return found


def compile_patcher(work_dir: pathlib.Path) -> tuple[str, str]:
    javac_exe, java_exe = find_java_tools()
    asm_jars = find_asm_jars()
    sep = ";" if sys.platform == "win32" else ":"
    asm_cp = sep.join(str(j) for j in asm_jars)
    src = work_dir / "S70DhIrisTogglePatcher.java"
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
    proc = subprocess.run(
        [javac_exe, "-cp", asm_cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return java_exe, f"{work_dir}{sep}{asm_cp}"


def rewrite_jar_with_classes(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".s70toggle.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            entries: dict[str, tuple[zipfile.ZipInfo, bytes]] = {}
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in entries:
                    raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                entries[info.filename] = (info, data)
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for name in sorted(entries.keys()):
                info, data = entries[name]
                out_info = zipfile.ZipInfo(name, date_time=ZIP_DT)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                fn_low = name.lower()
                if info.is_dir() or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar")):
                    out_info.compress_type = zipfile.ZIP_STORED
                else:
                    out_info.compress_type = info.compress_type
                zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def run_suite(
    suite: str,
    jar_path: pathlib.Path,
    apply: bool,
    java_exe: str,
    cp: str,
    work_dir: pathlib.Path,
) -> int:
    classes = IRIS_CLASSES if suite == "iris" else DH_CLASSES
    extract_dir = work_dir / f"ex_{suite}_{jar_path.stem}"
    extract_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in classes:
            if rel not in names:
                raise FileNotFoundError(f"Missing required class {rel} in {jar_path.name}")
            dst = extract_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(rel))

    mode = "apply" if apply else "check"
    proc = subprocess.run(
        [java_exe, "-cp", cp, "S70DhIrisTogglePatcher", suite, mode, str(extract_dir)],
        capture_output=True,
        text=True,
        errors="replace",
    )
    if proc.stdout.strip():
        print(f"[{suite.upper()}] {jar_path.name}: {proc.stdout.strip()}")
    if proc.stderr.strip():
        print(f"[{suite.upper()}] {jar_path.name} STDERR: {proc.stderr.strip()}", file=sys.stderr)

    if not apply:
        return proc.returncode

    if proc.returncode != 0:
        raise RuntimeError(f"Patcher failed for {jar_path.name} (rc={proc.returncode})")

    applied_count = 0
    for line in proc.stdout.splitlines():
        if line.startswith("APPLIED="):
            applied_count = int(line.split("=", 1)[1])
    if applied_count == 0:
        print(f"[{suite.upper()}] {jar_path.name}: ALREADY_APPLIED (sha256={sha256_file(jar_path)})")
        return 0

    replacements = {rel: (extract_dir / rel).read_bytes() for rel in classes}
    rewrite_jar_with_classes(jar_path, replacements)
    print(f"[{suite.upper()}] {jar_path.name}: PATCHED {applied_count} classes (sha256={sha256_file(jar_path)})")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Reproducible ASM patcher for DH 3.4.1 + Iris 1.12.5 toggle clear & depth-overwrite fixes (MC 26.4 / Java 25)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--check",
        metavar="PATH",
        help="Read-only check on JAR or mods directory (exit 0=patched, 1=pending, 2=error)",
    )
    mode.add_argument(
        "--apply",
        metavar="PATH",
        help="Apply patch idempotently in place to JAR or mods directory",
    )
    args = parser.parse_args()

    apply = args.apply is not None
    target = pathlib.Path(args.apply if apply else args.check)
    try:
        targets = locate_target_jars(target)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="s70_dh_iris_toggle_") as td:
        work_dir = pathlib.Path(td)
        try:
            java_exe, cp = compile_patcher(work_dir)
            worst_rc = 0
            for suite, jar_path in targets:
                rc = run_suite(suite, jar_path, apply, java_exe, cp, work_dir)
                if rc == 2:
                    return 2
                if rc != 0:
                    worst_rc = 1
            return worst_rc
        except Exception as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2


if __name__ == "__main__":
    raise SystemExit(main())
