#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for deeperdarker-neoforge-26.4-1.4.1.jar (#3623/#3654).

Fixes 4 portal bugs in OthersideTeleporter & OthersidePortalBlock:
1. Lazy config reads: clears OthersideTeleporter.<clinit> (stops classload-time
   ModConfigSpec.get() crash) and redirects PORTAL_WIDTH/PORTAL_HEIGHT getstatics
   to oalgo$portalWidth()/oalgo$portalHeight().
2. makePortal return bounds: replaces hardcoded FoundRectangle(pos, 2, 3) with
   FoundRectangle(pos, oalgo$portalWidth(), oalgo$portalHeight()).
3. makePortal safety: checks WorldBorder across full portal width (PORTAL_WIDTH-1),
   clamps fallback Y lower bound to 18 (above sculk_grime sea_level=17), and
   checkRegionForPlacement rejects fluid blocks below portal floor (y < 0).
4. OthersidePortalBlock.getPortalDestination: routes any non-Otherside dimension
   to Otherside (instead of sending Nether/End/UG/Aether/Age entries to Overworld).

Uses ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS (no COMPUTE_FRAMES),
CheckClassAdapter + BasicVerifier, and real HotSpot JVM `-Xverify:all`.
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

DEFAULT_ASM_DIR = Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm")
DEFAULT_JDK_BIN = Path(r"C:\oalgocraft\_build\jdk25\bin")
DEFAULT_MC_LIB_DIR = Path(r"C:\oalgocraft\_tech_lab_server\libraries")
DEFAULT_TARGET_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\deeperdarker-neoforge-26.4-1.4.1.jar")
DETERMINISTIC_ZIP_DATE = (2026, 1, 1, 0, 0, 0)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchDeeperDarkerPortal {
    static final String OT = "com/kyanite/deeperdarker/world/otherside/OthersideTeleporter";
    static final String OPB = "com/kyanite/deeperdarker/content/blocks/OthersidePortalBlock";
    static final String OD = "com/kyanite/deeperdarker/world/otherside/OthersideDimension";
    static final String CFG = "com/kyanite/deeperdarker/DeeperDarkerConfig";
    static final String INT_VAL = "net/neoforged/neoforge/common/ModConfigSpec$IntValue";
    static final String SL = "net/minecraft/server/level/ServerLevel";
    static final String BP = "net/minecraft/core/BlockPos";
    static final String MBP = "net/minecraft/core/BlockPos$MutableBlockPos";
    static final String DIR = "net/minecraft/core/Direction";
    static final String FR = "net/minecraft/util/BlockUtil$FoundRectangle";
    static final String BS = "net/minecraft/world/level/block/state/BlockState";
    static final String FS = "net/minecraft/world/level/material/FluidState";

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        return cn.methods.stream().anyMatch(m -> name.equals(m.name) && desc.equals(m.desc));
    }

    static void addIntConfigHelper(ClassNode cn, String name, String field) {
        if (hasMethod(cn, name, "()I")) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, name, "()I", null, null);
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CFG, "CONFIG", "L" + CFG + ";"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CFG, field, "L" + INT_VAL + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INT_VAL, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 1;
        mn.maxLocals = 0;
        cn.methods.add(mn);
    }

    static void addEmptyOrFluidHelper(ClassNode cn) {
        String desc = "(L" + SL + ";L" + BP + ";)Z";
        if (hasMethod(cn, "oalgo$isEmptyOrFluid", desc)) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$isEmptyOrFluid", desc, null, null);
        InsnList il = mn.instructions;
        LabelNode retTrue = new LabelNode();
        LabelNode retFalse = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "isEmptyBlock", "(L" + BP + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, retTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "getBlockState", "(L" + BP + ";)L" + BS + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BS, "getFluidState", "()L" + FS + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FS, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retTrue));
        il.add(retFalse);
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(retTrue);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 2;
        mn.maxLocals = 2;
        cn.methods.add(mn);
    }

    static void addSpanHelper(ClassNode cn) {
        if (hasMethod(cn, "oalgo$portalSpan", "()I")) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$portalSpan", "()I", null, null);
        InsnList il = mn.instructions;
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OT, "oalgo$portalWidth", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 3;
        mn.maxLocals = 0;
        cn.methods.add(mn);
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) n = n.getPrevious();
        return n;
    }

    static int patchTeleporter(ClassNode cn) {
        int changes = 0;
        boolean already = hasMethod(cn, "oalgo$portalWidth", "()I");
        if (already) {
            // Repair pass if a prior revision replaced Direction.DOWN move(Direction) with oalgo$portalSpan()
            for (MethodNode mn : cn.methods) {
                if (!"makePortal".equals(mn.name)) continue;
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                    AbstractInsnNode next = insn.getNext();
                    if (insn instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && MBP.equals(min.owner) && "move".equals(min.name) && ("(L" + DIR + ";I)L" + MBP + ";").equals(min.desc)) {
                        AbstractInsnNode pSpan = prevReal(min);
                        AbstractInsnNode pDir = pSpan == null ? null : prevReal(pSpan);
                        if (pSpan instanceof MethodInsnNode spanCall && OT.equals(spanCall.owner) && "oalgo$portalSpan".equals(spanCall.name)
                                && pDir instanceof FieldInsnNode fdir && DIR.equals(fdir.owner) && "DOWN".equals(fdir.name)) {
                            mn.instructions.remove(pSpan);
                            mn.instructions.set(min, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBP, "move", "(L" + DIR + ";)L" + MBP + ";", false));
                            changes++;
                        }
                    }
                    insn = next;
                }
            }
            return changes;
        }

        addIntConfigHelper(cn, "oalgo$portalWidth", "othersidePortalWidth");
        addIntConfigHelper(cn, "oalgo$portalHeight", "othersidePortalHeight");
        addSpanHelper(cn);
        addEmptyOrFluidHelper(cn);

        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name)) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables.clear();
                mn.instructions.add(new InsnNode(Opcodes.RETURN));
                changes++;
                continue;
            }
            if (mn.name.startsWith("oalgo$")) continue;

            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.GETSTATIC && OT.equals(fin.owner)) {
                    if ("PORTAL_WIDTH".equals(fin.name)) {
                        mn.instructions.set(fin, new MethodInsnNode(Opcodes.INVOKESTATIC, OT, "oalgo$portalWidth", "()I", false));
                        changes++;
                    } else if ("PORTAL_HEIGHT".equals(fin.name)) {
                        mn.instructions.set(fin, new MethodInsnNode(Opcodes.INVOKESTATIC, OT, "oalgo$portalHeight", "()I", false));
                        changes++;
                    }
                }
                if ("makePortal".equals(mn.name)) {
                    // 1) Expand ONLY horizontal WorldBorder move(direction) / move(direction.getOpposite()) -> move(dir, oalgo$portalSpan())
                    //    (NEVER touch Direction.DOWN vertical ground-search step!)
                    if (insn instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && MBP.equals(min.owner) && "move".equals(min.name) && ("(L" + DIR + ";)L" + MBP + ";").equals(min.desc)) {
                        AbstractInsnNode prev = prevReal(min);
                        boolean isDown = prev instanceof FieldInsnNode fdir && DIR.equals(fdir.owner) && "DOWN".equals(fdir.name);
                        if (!isDown) {
                            mn.instructions.insertBefore(min, new MethodInsnNode(Opcodes.INVOKESTATIC, OT, "oalgo$portalSpan", "()I", false));
                            mn.instructions.set(min, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBP, "move", "(L" + DIR + ";I)L" + MBP + ";", false));
                            changes++;
                        }
                    }
                    // 2) Fallback clamp lower bound 16 -> 18 (above sculk_grime sea_level=17)
                    if (insn instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKESTATIC
                            && "java/lang/Math".equals(min.owner) && "clamp".equals(min.name) && "(JII)I".equals(min.desc)) {
                        for (AbstractInsnNode p = prevReal(min); p != null; p = prevReal(p)) {
                            if (p instanceof IntInsnNode iin && iin.getOpcode() == Opcodes.BIPUSH && iin.operand == 16) {
                                iin.operand = 18;
                                changes++;
                                break;
                            }
                        }
                    }
                    // 3) Hardcoded FoundRectangle(pos, 2, 3) -> (pos, oalgo$portalWidth(), oalgo$portalHeight())
                    if (insn instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKESPECIAL
                            && FR.equals(min.owner) && "<init>".equals(min.name) && ("(L" + BP + ";II)V").equals(min.desc)) {
                        AbstractInsnNode pHeight = prevReal(min);
                        AbstractInsnNode pWidth = pHeight == null ? null : prevReal(pHeight);
                        if (pWidth != null && pWidth.getOpcode() == Opcodes.ICONST_2
                                && pHeight != null && pHeight.getOpcode() == Opcodes.ICONST_3) {
                            mn.instructions.set(pWidth, new MethodInsnNode(Opcodes.INVOKESTATIC, OT, "oalgo$portalWidth", "()I", false));
                            mn.instructions.set(pHeight, new MethodInsnNode(Opcodes.INVOKESTATIC, OT, "oalgo$portalHeight", "()I", false));
                            changes++;
                        }
                    }
                }
                if ("checkRegionForPlacement".equals(mn.name)) {
                    if (insn instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && SL.equals(min.owner) && "isEmptyBlock".equals(min.name) && ("(L" + BP + ";)Z").equals(min.desc)) {
                        mn.instructions.set(min, new MethodInsnNode(Opcodes.INVOKESTATIC, OT, "oalgo$isEmptyOrFluid", "(L" + SL + ";L" + BP + ";)Z", false));
                        changes++;
                    }
                }
                insn = next;
            }
        }
        return changes;
    }

    static int patchPortalBlock(ClassNode cn) {
        int changes = 0;
        for (MethodNode mn : cn.methods) {
            if (!"getPortalDestination".equals(mn.name)) continue;
            // Collect first 3 GETSTATIC ResourceKey refs: OVERWORLD, OTHERSIDE_LEVEL, OVERWORLD -> swap to OTHERSIDE_LEVEL, OVERWORLD, OTHERSIDE_LEVEL
            List<FieldInsnNode> keys = new ArrayList<>();
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null && keys.size() < 3; insn = insn.getNext()) {
                if (insn instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.GETSTATIC
                        && "Lnet/minecraft/resources/ResourceKey;".equals(fin.desc)
                        && ("OVERWORLD".equals(fin.name) || "OTHERSIDE_LEVEL".equals(fin.name))) {
                    keys.add(fin);
                }
            }
            if (keys.size() != 3) throw new IllegalStateException("Unexpected getPortalDestination keys: " + keys.size());
            if ("OTHERSIDE_LEVEL".equals(keys.get(0).name) && "OVERWORLD".equals(keys.get(1).name) && "OTHERSIDE_LEVEL".equals(keys.get(2).name)) {
                return 0; // already patched
            }
            if (!("OVERWORLD".equals(keys.get(0).name) && "OTHERSIDE_LEVEL".equals(keys.get(1).name) && "OVERWORLD".equals(keys.get(2).name))) {
                throw new IllegalStateException("Unexpected getPortalDestination pattern!");
            }
            keys.get(0).owner = OD;
            keys.get(0).name = "OTHERSIDE_LEVEL";
            keys.get(1).owner = "net/minecraft/world/level/Level";
            keys.get(1).name = "OVERWORLD";
            keys.get(2).owner = OD;
            keys.get(2).name = "OTHERSIDE_LEVEL";
            changes = 1;
        }
        return changes;
    }

    static void verifyAsm(byte[] bytes, String clsName) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(new CheckClassAdapter(cn, false), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) analyzer.analyze(cn.name, mn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path jarPath = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);
        String[] targets = { OT + ".class", OPB + ".class" };
        int totalChanges = 0;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String entryName : targets) {
                ZipEntry ze = zf.getEntry(entryName);
                if (ze == null) throw new FileNotFoundException("Missing required entry: " + entryName);
                byte[] orig;
                try (InputStream is = zf.getInputStream(ze)) { orig = is.readAllBytes(); }
                ClassNode cn = new ClassNode();
                new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);
                int c = entryName.equals(OT + ".class") ? patchTeleporter(cn) : patchPortalBlock(cn);
                if (c > 0) {
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] out = cw.toByteArray();
                    verifyAsm(out, cn.name);
                    totalChanges += c;
                    System.out.println("PATCHED " + entryName + " changes=" + c + " bytes=" + out.length);
                    if ("apply".equals(mode)) {
                        Path dest = outDir.resolve(entryName);
                        Files.createDirectories(dest.getParent());
                        Files.write(dest, out);
                    }
                } else {
                    verifyAsm(orig, cn.name);
                    System.out.println("ALREADY_PATCHED " + entryName);
                }
            }
        }
        System.out.println("ASM_SUMMARY changes=" + totalChanges);
    }
}
"""

JAVA_JVM_VERIFY = r"""
import java.net.*;
import java.nio.file.*;
import java.util.*;

public class VerifyClasses {
    public static void main(String[] args) throws Exception {
        List<URL> urls = new ArrayList<>();
        for (int i = 0; i < args.length; i++) {
            if ("--classes".equals(args[i])) {
                String[] names = args[i + 1].split(",");
                try (URLClassLoader cl = new URLClassLoader(urls.toArray(new URL[0]), ClassLoader.getPlatformClassLoader())) {
                    int ok = 0;
                    for (String n : names) {
                        Class<?> c = Class.forName(n, false, cl);
                        c.getDeclaredMethods();
                        ok++;
                    }
                    System.out.println("JVM_VERIFY_OK classes=" + ok);
                }
                return;
            }
            Path p = Paths.get(args[i]);
            if (Files.isDirectory(p)) {
                try (var stream = Files.walk(p)) {
                    for (Path f : stream.filter(x -> x.toString().endsWith(".jar")).toList()) {
                        urls.add(f.toUri().toURL());
                    }
                }
            } else if (Files.exists(p)) {
                urls.add(p.toUri().toURL());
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


def find_asm_cp(asm_dir: Path) -> str:
    jars = sorted(str(p) for p in asm_dir.rglob("*.jar"))
    if not jars:
        raise FileNotFoundError(f"No OW2 ASM jars under {asm_dir}")
    return os.pathsep.join(jars)


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
        for info in zin.infolist():
            name = info.filename
            data = updates[name] if name in updates else zin.read(name)
            zi = zipfile.ZipInfo(name, date_time=DETERMINISTIC_ZIP_DATE)
            zi.external_attr = info.external_attr
            is_jij = name.startswith("META-INF/jarjar/") and name.endswith(".jar")
            zi.compress_type = zipfile.ZIP_STORED if (is_jij or info.is_dir()) else zipfile.ZIP_DEFLATED
            zout.writestr(zi, data)
    os.replace(tmp_path, jar_path)


def check_jar_health(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"testzip failed on entry: {bad}")
        bad_jij = [
            info.filename for info in zf.infolist()
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
            and info.compress_type != zipfile.ZIP_STORED
        ]
        if bad_jij:
            raise RuntimeError(f"Compressed JiJ entries: {bad_jij}")


def run_jvm_verify(jar_path: Path, jdk_bin: Path, mc_lib_dir: Path, td: Path) -> None:
    src = td / "VerifyClasses.java"
    src.write_text(JAVA_JVM_VERIFY, encoding="utf-8")
    subprocess.check_call([str(jdk_bin / "javac.exe"), str(src)])
    classes = ",".join([
        "com.kyanite.deeperdarker.world.otherside.OthersideTeleporter",
        "com.kyanite.deeperdarker.content.blocks.OthersidePortalBlock",
    ])
    out = subprocess.check_output(
        [str(jdk_bin / "java.exe"), "-Xverify:all", "-cp", str(td), "VerifyClasses", str(jar_path), str(mc_lib_dir), "--classes", classes],
        text=True,
    )
    print(out.strip())


def process_jar(jar_path: Path, mode: str, asm_dir: Path, jdk_bin: Path, mc_lib_dir: Path, verify_jvm: bool) -> int:
    asm_cp = find_asm_cp(asm_dir)
    with tempfile.TemporaryDirectory(prefix="dd_portal_") as td_s:
        td = Path(td_s)
        src = td / "PatchDeeperDarkerPortal.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        out_dir = td / "out"
        subprocess.check_call([str(jdk_bin / "javac.exe"), "-cp", asm_cp, str(src)])
        out = subprocess.check_output(
            [str(jdk_bin / "java.exe"), "-cp", f"{td}{os.pathsep}{asm_cp}", "PatchDeeperDarkerPortal", mode, str(jar_path), str(out_dir)],
            text=True,
        )
        print(out.strip())
        changes = 0
        for line in out.splitlines():
            if line.startswith("ASM_SUMMARY changes="):
                changes = int(line.split("changes=")[1].split()[0])
        updates: dict[str, bytes] = {}
        if mode == "apply" and out_dir.exists():
            for f in sorted(out_dir.rglob("*.class")):
                updates[f.relative_to(out_dir).as_posix()] = f.read_bytes()
        if mode == "apply" and updates:
            rewrite_jar(jar_path, updates)
            check_jar_health(jar_path)
            if verify_jvm:
                run_jvm_verify(jar_path, jdk_bin, mc_lib_dir, td)
            print(f"APPLIED entries={len(updates)} sha256={sha256_file(jar_path)} size={jar_path.stat().st_size}")
        elif mode == "apply":
            check_jar_health(jar_path)
            if verify_jvm:
                run_jvm_verify(jar_path, jdk_bin, mc_lib_dir, td)
            print(f"NO-OP sha256={sha256_file(jar_path)} size={jar_path.stat().st_size}")
        return 1 if changes > 0 else 0


def run_self_test(jar_path: Path, asm_dir: Path, jdk_bin: Path, mc_lib_dir: Path) -> None:
    print("=== SELF-TEST deeperdarker_portal ===")
    with tempfile.TemporaryDirectory(prefix="dd_portal_st_") as td_s:
        td = Path(td_s)
        c1, c2 = td / "d1.jar", td / "d2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        p1 = process_jar(c1, "apply", asm_dir, jdk_bin, mc_lib_dir, True)
        h1 = sha256_file(c1)
        assert process_jar(c1, "check", asm_dir, jdk_bin, mc_lib_dir, False) == 0
        assert process_jar(c1, "apply", asm_dir, jdk_bin, mc_lib_dir, False) == 0
        assert h1 == sha256_file(c1)
        process_jar(c2, "apply", asm_dir, jdk_bin, mc_lib_dir, False)
        assert h1 == sha256_file(c2)
        neg = td / "neg.jar"
        with zipfile.ZipFile(neg, "w") as zn:
            zn.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            process_jar(neg, "check", asm_dir, jdk_bin, mc_lib_dir, False)
        except Exception:
            neg_ok = True
        assert neg_ok
        print(f"SELF-TEST PASS pre_pending={p1} IDEM=True DET=True NEG=True testzip=None bad_jij=0 sha256={h1}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jar", type=Path, default=DEFAULT_TARGET_JAR)
    ap.add_argument("--asm-dir", type=Path, default=DEFAULT_ASM_DIR)
    ap.add_argument("--jdk-bin", type=Path, default=DEFAULT_JDK_BIN)
    ap.add_argument("--mc-lib-dir", type=Path, default=DEFAULT_MC_LIB_DIR)
    ap.add_argument("--verify-jvm", action="store_true")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        run_self_test(args.jar, args.asm_dir, args.jdk_bin, args.mc_lib_dir)
        return 0
    mode = "check" if args.check else "apply"
    pending = process_jar(args.jar, mode, args.asm_dir, args.jdk_bin, args.mc_lib_dir, args.verify_jvm or mode == "apply")
    if args.check:
        print(f"CHECK_RESULT={'NEEDS_PATCH' if pending > 0 else 'CLEAN'} pending={pending}")
        return 1 if pending > 0 else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
