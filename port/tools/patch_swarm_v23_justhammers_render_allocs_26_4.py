#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher eliminating per-frame stream allocs in JustHammers-Suite on MC 26.4.

Fixes (JustHammers-Suite-26.4.jar, merged-suites-v2):
  pro/mikey/justhammers/client/SelectionOutlineRender.render:
    Replaces BlockPos.betweenClosedStream(BoundingBox).iterator() (allocated every
    rendered frame while holding any hammer!) with a zero-alloc BlockPos.MutableBlockPos
    triple loop over BoundingBox.{minX..maxX, minY..maxY, minZ..maxZ}.

Uses OW2 ASM 9.x (EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames +
CheckClassAdapter + BasicVerifier + real JVM -Xverify:all). Preserves ZIP_STORED JiJ.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v2\JustHammers-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TARGET_CLASSES = (
    "pro/mikey/justhammers/client/SelectionOutlineRender.class",
)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchJustHammersAllocs {
    static final String MARKER = "oalgo$jhRenderAllocs264";
    static final String OWNER = "pro/mikey/justhammers/client/SelectionOutlineRender";
    static final String CLEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    static final String CAM = "net/minecraft/client/Camera";
    static final String POSE = "com/mojang/blaze3d/vertex/PoseStack";
    static final String COL = "net/minecraft/client/renderer/SubmitNodeCollector";
    static final String BPOS = "net/minecraft/core/BlockPos";
    static final String MPOS = "net/minecraft/core/BlockPos$MutableBlockPos";
    static final String BB = "net/minecraft/world/level/levelgen/structure/BoundingBox";
    static final String BSTATE = "net/minecraft/world/level/block/state/BlockState";
    static final String FSTATE = "net/minecraft/world/level/material/FluidState";
    static final String VSHAPE = "net/minecraft/world/phys/shapes/VoxelShape";

    static boolean hasMarker(ClassNode cn) {
        for (MethodNode mn : cn.methods) if (mn.name.equals(MARKER) && mn.desc.equals("()V")) return true;
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (hasMarker(cn)) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, MARKER, "()V", null, null);
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        throw new IllegalStateException("Missing " + cn.name + "." + name + desc);
    }

    static void patchRender(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "render", "(L" + CLEVEL + ";L" + CAM + ";L" + POSE + ";L" + COL + ";)V");
        // Find `betweenClosedStream(BoundingBox)` call and final `popPose(); return;`
        MethodInsnNode streamCall = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.INVOKESTATIC) {
                MethodInsnNode mi = (MethodInsnNode) insn;
                if (mi.owner.equals(BPOS) && mi.name.equals("betweenClosedStream") && mi.desc.equals("(L" + BB + ";)Ljava/util/stream/Stream;")) {
                    streamCall = mi;
                    break;
                }
            }
        }
        if (streamCall == null) throw new IllegalStateException("betweenClosedStream(BoundingBox) not found");
        // Delete from ALOAD 16 just before streamCall to end of method and replace with zero-alloc triple loop.
        AbstractInsnNode startDel = streamCall.getPrevious();
        while (startDel != null && (startDel instanceof LineNumberNode || startDel instanceof LabelNode)) startDel = startDel.getPrevious();
        if (startDel == null || startDel.getOpcode() != Opcodes.ALOAD || ((VarInsnNode) startDel).var != 16) {
            throw new IllegalStateException("Expected ALOAD 16 before betweenClosedStream");
        }
        AbstractInsnNode cur = startDel;
        while (cur != null) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            cur = next;
        }
        mn.localVariables.clear();

        InsnList il = mn.instructions;
        // Exact live locals up to 16:
        Object[] base17 = {
            CLEVEL, CAM, POSE, COL,
            "net/minecraft/client/player/LocalPlayer",
            "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack",
            "net/minecraft/world/phys/HitResult",
            "net/minecraft/world/item/Item", "net/minecraft/world/item/ItemStack",
            "pro/mikey/justhammers/HammerItem", BPOS, "net/minecraft/core/Direction",
            BSTATE, "net/minecraft/world/item/component/Tool", Opcodes.INTEGER, BB
        };
        // New locals: 17=mpos, 18=x, 19=y, 20=z, 21=state, 22=fluid, 23=shape, 24=maxX, 25=maxY, 26=maxZ
        il.add(new TypeInsnNode(Opcodes.NEW, MPOS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MPOS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 17));
        il.add(new VarInsnNode(Opcodes.ALOAD, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BB, "maxX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 24));
        il.add(new VarInsnNode(Opcodes.ALOAD, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BB, "maxY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 25));
        il.add(new VarInsnNode(Opcodes.ALOAD, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BB, "maxZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 26));

        LabelNode loopX = new LabelNode(), loopY = new LabelNode(), endY = new LabelNode();
        LabelNode loopZ = new LabelNode(), endZ = new LabelNode(), nextZ = new LabelNode(), done = new LabelNode();

        java.util.List<Object> fxL = new java.util.ArrayList<>(java.util.Arrays.asList(base17));
        fxL.add(MPOS); fxL.add(Opcodes.INTEGER);
        Object[] fxFull = {
            CLEVEL, CAM, POSE, COL,
            "net/minecraft/client/player/LocalPlayer",
            "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack",
            "net/minecraft/world/phys/HitResult",
            "net/minecraft/world/item/Item", "net/minecraft/world/item/ItemStack",
            "pro/mikey/justhammers/HammerItem", BPOS, "net/minecraft/core/Direction",
            BSTATE, "net/minecraft/world/item/component/Tool", Opcodes.INTEGER, BB,
            MPOS, Opcodes.INTEGER, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        };
        Object[] fyFull = fxFull.clone(); fyFull[19] = Opcodes.INTEGER;
        Object[] fzFull = fyFull.clone(); fzFull[20] = Opcodes.INTEGER;

        il.add(new VarInsnNode(Opcodes.ALOAD, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BB, "minX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 18));
        il.add(loopX);
        il.add(new FrameNode(Opcodes.F_NEW, fxFull.length, fxFull, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 18));
        il.add(new VarInsnNode(Opcodes.ILOAD, 24));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, done));

        il.add(new VarInsnNode(Opcodes.ALOAD, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BB, "minY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 19));
        il.add(loopY);
        il.add(new FrameNode(Opcodes.F_NEW, fyFull.length, fyFull, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        il.add(new VarInsnNode(Opcodes.ILOAD, 25));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endY));

        il.add(new VarInsnNode(Opcodes.ALOAD, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BB, "minZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 20));
        il.add(loopZ);
        il.add(new FrameNode(Opcodes.F_NEW, fzFull.length, fzFull, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 20));
        il.add(new VarInsnNode(Opcodes.ILOAD, 26));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endZ));

        il.add(new VarInsnNode(Opcodes.ALOAD, 17));
        il.add(new VarInsnNode(Opcodes.ILOAD, 18));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        il.add(new VarInsnNode(Opcodes.ILOAD, 20));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MPOS, "set", "(III)L" + MPOS + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 17));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, nextZ));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 17));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLEVEL, "getBlockState", "(L" + BPOS + ";)L" + BSTATE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 21));
        il.add(new VarInsnNode(Opcodes.ALOAD, 21));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "isAir", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, nextZ));

        il.add(new VarInsnNode(Opcodes.ALOAD, 21));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "getFluidState", "()L" + FSTATE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 22));
        il.add(new VarInsnNode(Opcodes.ALOAD, 22));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FSTATE, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nextZ));

        il.add(new VarInsnNode(Opcodes.ALOAD, 21));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 17));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/phys/shapes/CollisionContext", "empty", "()Lnet/minecraft/world/phys/shapes/CollisionContext;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "getVisualShape", "(Lnet/minecraft/world/level/BlockGetter;L" + BPOS + ";Lnet/minecraft/world/phys/shapes/CollisionContext;)L" + VSHAPE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 23));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE, "pushPose", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 18)); il.add(new InsnNode(Opcodes.I2F));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19)); il.add(new InsnNode(Opcodes.I2F));
        il.add(new VarInsnNode(Opcodes.ILOAD, 20)); il.add(new InsnNode(Opcodes.I2F));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE, "translate", "(FFF)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 23));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/renderer/rendertype/RenderTypes", "lines", "()Lnet/minecraft/client/renderer/rendertype/RenderType;", false));
        il.add(new LdcInsnNode(-16777216));
        il.add(new LdcInsnNode(4.0f));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COL, "submitShapeOutline", "(L" + POSE + ";L" + VSHAPE + ";Lnet/minecraft/client/renderer/rendertype/RenderType;IFZ)V", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE, "popPose", "()V", false));

        il.add(nextZ);
        il.add(new FrameNode(Opcodes.F_NEW, fzFull.length, fzFull, 0, new Object[]{}));
        il.add(new IincInsnNode(20, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopZ));
        il.add(endZ);
        il.add(new FrameNode(Opcodes.F_NEW, fyFull.length, fyFull, 0, new Object[]{}));
        il.add(new IincInsnNode(19, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopY));
        il.add(endY);
        il.add(new FrameNode(Opcodes.F_NEW, fxFull.length, fxFull, 0, new Object[]{}));
        il.add(new IincInsnNode(18, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopX));

        il.add(done);
        il.add(new FrameNode(Opcodes.F_NEW, base17.length, base17, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE, "popPose", "()V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 8;
        mn.maxLocals = 27;
    }

    static void verify(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) analyzer.analyze(cn.name, mn);
    }

    static byte[] patchClass(byte[] in) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        if (!cn.name.equals(OWNER)) throw new IllegalArgumentException("Unexpected class: " + cn.name);
        patchRender(cn);
        addMarker(cn);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        try { verify(out); } catch (Throwable t) { throw new RuntimeException("verify failed for " + cn.name, t); }
        return out;
    }

    static boolean checkClass(byte[] in) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG);
        if (!cn.name.equals(OWNER)) throw new IllegalArgumentException("Unexpected class: " + cn.name);
        return hasMarker(cn);
    }

    public static void main(String[] args) throws Exception {
        if (args[0].equals("check")) {
            System.out.println(checkClass(Files.readAllBytes(Path.of(args[1]))) ? "PATCHED" : "UNPATCHED");
        } else if (args[0].equals("patch")) {
            byte[] res = patchClass(Files.readAllBytes(Path.of(args[1])));
            if (res == null) System.out.println("ALREADY_PATCHED");
            else {
                Files.write(Path.of(args[2]), res);
                System.out.println("PATCHED");
            }
        } else throw new IllegalArgumentException("Bad mode: " + args[0]);
    }
}
"""

JVM_VERIFY_JAVA = r"""
public class JvmVerifyJh {
    public static void main(String[] args) throws Exception {
        ClassLoader cl = JvmVerifyJh.class.getClassLoader();
        for (String name : args) {
            try {
                Class.forName(name, false, cl).getDeclaredMethods();
                System.out.println("OK " + name);
            } catch (VerifyError | ClassFormatError e) {
                System.out.println("VERIFY_FAIL " + name + ": " + e);
                System.exit(1);
            } catch (NoClassDefFoundError | TypeNotPresentException e) {
                System.out.println("OK_LINK " + name + " (" + e.getMessage() + ")");
            }
        }
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_asm_cp() -> str:
    roots = [
        Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm",
    ]
    mods = ("asm", "asm-tree", "asm-analysis", "asm-util", "asm-commons")
    for root in roots:
        if not root.exists():
            continue
        found = [str(sorted((root / m).rglob("*.jar"))[-1]) for m in mods if (root / m).exists() and list((root / m).rglob("*.jar"))]
        if len(found) == len(mods):
            return os.pathsep.join(found)
    raise RuntimeError("OW2 ASM 9.x JARs not found")


def compile_helper(wd: Path, asm_cp: str) -> None:
    src = wd / "PatchJustHammersAllocs.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def run_helper(wd: Path, asm_cp: str, *args: str) -> str:
    res = subprocess.run(["java", "-cp", f"{wd}{os.pathsep}{asm_cp}", "PatchJustHammersAllocs", *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Helper failed (rc={res.returncode}):\n{res.stdout}")
    return res.stdout.strip()


def verify_jar_integrity(jar_path: Path) -> tuple[str | None, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij.append(info.filename)
    return bad, bad_jij


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        tmp = wd / "chk_SelectionOutlineRender.class"
        tmp.write_bytes(zf.read(TARGET_CLASSES[0]))
        return run_helper(wd, asm_cp, "check", str(tmp))


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        inp = wd / "in_SelectionOutlineRender.class"
        outp = wd / "out_SelectionOutlineRender.class"
        inp.write_bytes(zf.read(TARGET_CLASSES[0]))
        if run_helper(wd, asm_cp, "patch", str(inp), str(outp)) != "PATCHED":
            return "ALREADY_PATCHED"
        patched_bytes = outp.read_bytes()
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for info in zin.infolist():
            data = patched_bytes if info.filename == TARGET_CLASSES[0] else zin.read(info.filename)
            ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME if info.filename == TARGET_CLASSES[0] else info.date_time)
            ni.compress_type = zipfile.ZIP_STORED if (info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")) else info.compress_type
            ni.external_attr = info.external_attr
            zout.writestr(ni, data)
    bad, bad_jij = verify_jar_integrity(tmp_jar)
    if bad is not None or bad_jij:
        tmp_jar.unlink(missing_ok=True)
        raise RuntimeError(f"Integrity failed: testzip={bad}, bad_jij={bad_jij}")
    os.replace(tmp_jar, jar_path)
    return "PATCHED"


def run_javap_check(jar_path: Path) -> None:
    cls_names = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
    res = subprocess.run(["javap", "-cp", str(jar_path), "-p", "-c", "-v", *cls_names], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if "Error:" in res.stdout:
        raise RuntimeError(f"javap Error in {jar_path}")


def run_jvm_verify(jar_path: Path, wd: Path) -> str:
    mc_client = Path.home() / ".gradle" / "caches" / "neoformruntime" / "artifacts" / "minecraft_26.4_client.jar"
    cp_parts = [str(wd), str(jar_path)]
    if mc_client.exists():
        cp_parts.append(str(mc_client))
    lib_dir = Path(r"C:\oalgocraft\_tech_lab_server\libraries")
    if lib_dir.exists():
        cp_parts.extend(str(p) for p in sorted(lib_dir.rglob("*.jar")))
    src = wd / "JvmVerifyJh.java"
    src.write_text(JVM_VERIFY_JAVA, encoding="utf-8")
    subprocess.run(["javac", str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    argfile = wd / "jh_verify.args"
    argfile.write_text(f"-cp\n{os.pathsep.join(cp_parts)}\n", encoding="utf-8")
    res = subprocess.run(["java", "-Xverify:all", f"@{argfile}", "JvmVerifyJh", *[c[:-6].replace("/", ".") for c in TARGET_CLASSES]], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0 or "VERIFY_FAIL" in res.stdout:
        raise RuntimeError(f"JVM verify failed:\n{res.stdout}")
    return f"VERIFIED_ALL={len(TARGET_CLASSES)}"


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="jh_allocs_selftest_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        s1, s2 = wd / "c1.jar", wd / "c2.jar"
        shutil.copy2(jar_path, s1)
        shutil.copy2(jar_path, s2)
        r1 = apply_jar(s1, wd, asm_cp)
        h1 = sha256_file(s1)
        idem = (apply_jar(s1, wd, asm_cp) == "ALREADY_PATCHED") and (h1 == sha256_file(s1))
        apply_jar(s2, wd, asm_cp)
        det = h1 == sha256_file(s2)
        bad, bad_jij = verify_jar_integrity(s1)
        run_javap_check(s1)
        jvm_v = run_jvm_verify(s1, wd)
        neg_ok = False
        neg = wd / "neg.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            neg.write_bytes(zf.read("pro/mikey/justhammers/HammerItem.class"))
        try:
            run_helper(wd, asm_cp, "check", str(neg))
        except RuntimeError:
            neg_ok = True
        print(f"SELF_TEST r1={r1} IDEM={idem} DET={det} NEG={neg_ok} testzip={bad} bad_jij={len(bad_jij)} javap_err=0 jvm={jvm_v} sha256={h1[:12]}")
        if not (idem and det and neg_ok and bad is None and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(args.jar)
        return 0
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="jh_allocs_patch_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.check:
            st = check_jar(args.jar, wd, asm_cp)
            print(f"CHECK {args.jar.name}: {st}")
            return 0 if st == "PATCHED" else 1
        res = apply_jar(args.jar, wd, asm_cp)
        run_javap_check(args.jar)
        print(f"APPLY {args.jar.name}: {res} sha256={sha256_file(args.jar)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
