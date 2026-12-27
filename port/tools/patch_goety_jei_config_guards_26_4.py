#!/usr/bin/env python3
"""Guard Goety enchantment hooks against unloaded ModConfigSpec reads on JEI-AsyncStart.

Fixes 663x ERROR spam in client logs (e.g. ec524d5d.log:5446..21137, 221x each for
goety:sculk_grower, goety:biting_focus, goety:shredding_focus) when JEI's background
AnvilRecipeMaker.getBookEnchantmentRecipes runs while client disconnect unloads configs:
  java.lang.IllegalStateException: Cannot get config value before config is loaded.

Targets in goety-3.2.3.jar:
  1. com/Polarice3/Goety/common/items/block/EnchantableBlockItem
       supportsEnchantment(ItemStack, Holder)Z -> MainConfig.SculkGrowerPotency (MainConfig.SPEC)
  2. com/Polarice3/Goety/common/magic/spells/FangSpell
       acceptedEnchantments()Ljava/util/List; -> SpellConfig.FangGainSouls (SpellConfig.SPEC)
  3. com/Polarice3/Goety/common/magic/spells/SpikeSpell
       acceptedEnchantments()Ljava/util/List; -> SpellConfig.SpikeGainSouls (SpellConfig.SPEC)

Each target gets a private static synthetic helper `oalgo$safeConfigGet(ConfigValue, ModConfigSpec)`
that checks `spec != null && spec.isLoaded()`, catches `IllegalStateException` for TOCTOU races if
the config unloads between `isLoaded()` and `get()`, and falls back to `cv.getDefault()`.

Uses OW2 ASM 9.x with ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS, explicit F_NEW frames
(never COMPUTE_FRAMES), CheckClassAdapter, and BasicVerifier. Deterministic and idempotent.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_paths,
    find_java_tool,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

JAR_NAME = "goety-3.2.3.jar"
CLASS_TARGETS = (
    "com/Polarice3/Goety/common/items/block/EnchantableBlockItem.class",
    "com/Polarice3/Goety/common/magic/spells/FangSpell.class",
    "com/Polarice3/Goety/common/magic/spells/SpikeSpell.class",
)

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchGoetyJeiConfigGuards implements Opcodes {
    static final String SPEC_CLS = "net/neoforged/neoforge/common/ModConfigSpec";
    static final String SPEC_DESC = "L" + SPEC_CLS + ";";
    static final String CV_CLS = "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue";
    static final String CV_DESC = "L" + CV_CLS + ";";
    static final String HELPER_NAME = "oalgo$safeConfigGet";
    static final String HELPER_DESC = "(" + CV_DESC + SPEC_DESC + ")Ljava/lang/Object;";
    static final String ISE_CLS = "java/lang/IllegalStateException";

    record Target(String classFile, String methodName, String methodDesc, String cfgOwner, String cfgField, String specOwner, String specField) {}

    static final Target[] TARGETS = {
        new Target(
            "com/Polarice3/Goety/common/items/block/EnchantableBlockItem.class",
            "supportsEnchantment",
            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/core/Holder;)Z",
            "com/Polarice3/Goety/config/MainConfig", "SculkGrowerPotency",
            "com/Polarice3/Goety/config/MainConfig", "SPEC"
        ),
        new Target(
            "com/Polarice3/Goety/common/magic/spells/FangSpell.class",
            "acceptedEnchantments",
            "()Ljava/util/List;",
            "com/Polarice3/Goety/config/SpellConfig", "FangGainSouls",
            "com/Polarice3/Goety/config/SpellConfig", "SPEC"
        ),
        new Target(
            "com/Polarice3/Goety/common/magic/spells/SpikeSpell.class",
            "acceptedEnchantments",
            "()Ljava/util/List;",
            "com/Polarice3/Goety/config/SpellConfig", "SpikeGainSouls",
            "com/Polarice3/Goety/config/SpellConfig", "SPEC"
        ),
    };

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    static MethodNode buildHelper() {
        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, HELPER_NAME, HELPER_DESC, null, null);
        InsnList il = m.instructions;
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();
        LabelNode fallback = new LabelNode();

        // if (spec != null && spec.isLoaded()) { try { return cv.get(); } catch (IllegalStateException ignored) {} }
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, fallback));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SPEC_CLS, "isLoaded", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, fallback));

        il.add(tryStart);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CV_CLS, "get", "()Ljava/lang/Object;", false));
        il.add(tryEnd);
        il.add(new InsnNode(ARETURN));

        il.add(catchHandler);
        il.add(new FrameNode(F_NEW, 2, new Object[]{CV_CLS, SPEC_CLS}, 1, new Object[]{ISE_CLS}));
        il.add(new InsnNode(POP));

        il.add(fallback);
        il.add(new FrameNode(F_NEW, 2, new Object[]{CV_CLS, SPEC_CLS}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CV_CLS, "getDefault", "()Ljava/lang/Object;", false));
        il.add(new InsnNode(ARETURN));

        m.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, ISE_CLS));
        m.maxLocals = 2;
        m.maxStack = 2;
        return m;
    }

    static byte[] emitVerified(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0 || mn.instructions.size() == 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static boolean processTarget(Path workDir, Target t, boolean checkOnly) throws Exception {
        Path p = workDir.resolve(t.classFile);
        byte[] raw = Files.readAllBytes(p);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode mn = findMethod(cn, t.methodName, t.methodDesc);
        if (mn == null) {
            throw new IllegalStateException("Missing method " + t.classFile + " " + t.methodName + t.methodDesc);
        }

        boolean hasHelper = findMethod(cn, HELPER_NAME, HELPER_DESC) != null;
        int unguarded = 0;
        int guarded = 0;
        List<MethodInsnNode> toReplace = new ArrayList<>();

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == GETSTATIC
                    && fi.owner.equals(t.cfgOwner)
                    && fi.name.equals(t.cfgField)
                    && fi.desc.equals(CV_DESC)) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof MethodInsnNode mi
                        && mi.getOpcode() == INVOKEVIRTUAL
                        && mi.owner.equals(CV_CLS)
                        && mi.name.equals("get")
                        && mi.desc.equals("()Ljava/lang/Object;")) {
                    unguarded++;
                    toReplace.add(mi);
                } else if (nx instanceof FieldInsnNode sfi
                        && sfi.getOpcode() == GETSTATIC
                        && sfi.owner.equals(t.specOwner)
                        && sfi.name.equals(t.specField)
                        && sfi.desc.equals(SPEC_DESC)) {
                    AbstractInsnNode call = nextReal(nx);
                    if (call instanceof MethodInsnNode cmi
                            && cmi.getOpcode() == INVOKESTATIC
                            && cmi.owner.equals(cn.name)
                            && cmi.name.equals(HELPER_NAME)
                            && cmi.desc.equals(HELPER_DESC)) {
                        guarded++;
                    }
                }
            }
        }

        boolean isAlreadyPatched = hasHelper && unguarded == 0 && guarded == 1;
        if (checkOnly) {
            if (!isAlreadyPatched) {
                System.out.println("UNPATCHED: " + t.classFile + " " + t.methodName + " (helper=" + hasHelper + " unguarded=" + unguarded + " guarded=" + guarded + ")");
                return false;
            }
            return true;
        }

        if (isAlreadyPatched) return true;
        if (unguarded != 1 || guarded != 0) {
            throw new IllegalStateException("Unexpected call-site state in " + t.classFile + " " + t.methodName + ": unguarded=" + unguarded + " guarded=" + guarded);
        }

        if (!hasHelper) {
            cn.methods.add(buildHelper());
        }
        MethodInsnNode targetCall = toReplace.get(0);
        InsnList repl = new InsnList();
        repl.add(new FieldInsnNode(GETSTATIC, t.specOwner, t.specField, SPEC_DESC));
        repl.add(new MethodInsnNode(INVOKESTATIC, cn.name, HELPER_NAME, HELPER_DESC, false));
        mn.instructions.insertBefore(targetCall, repl);
        mn.instructions.remove(targetCall);

        byte[] out = emitVerified(cn);
        Files.write(p, out);
        return true;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = "check".equals(args[0]);
        Path workDir = Path.of(args[1]);
        boolean ok = true;
        for (Target t : TARGETS) {
            if (!processTarget(workDir, t, checkOnly)) ok = false;
        }
        System.exit(ok ? 0 : 1);
    }
}
"""


def _resolve_jar(target: Path) -> Path:
    if target.is_dir():
        return target / JAR_NAME
    return target


def _compile_helper(tmp: Path) -> str:
    asm_jars = find_asm_paths()
    cp = ";".join(str(p) for p in asm_jars)
    src = tmp / "PatchGoetyJeiConfigGuards.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    javac = find_java_tool("javac")
    res = subprocess.run(
        [javac, "-encoding", "UTF-8", "-cp", cp, "-d", str(tmp), str(src)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}")
    return cp + ";" + str(tmp)


def process_jar(jar_path: Path, check_only: bool) -> int:
    if not jar_path.is_file():
        print(f"MISSING_JAR: {jar_path}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="patch_goety_jei_cfg_") as td:
        tmp = Path(td)
        work = tmp / "work"
        work.mkdir()
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            missing = [t for t in CLASS_TARGETS if t not in names]
            if missing:
                print(f"MISSING_CLASSES: {missing}", file=sys.stderr)
                return 2
            originals: dict[str, bytes] = {}
            for t in CLASS_TARGETS:
                data = z.read(t)
                originals[t] = data
                out = work / t
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(data)

        cp = _compile_helper(tmp)
        java = find_java_tool("java")
        mode = "check" if check_only else "apply"
        res = subprocess.run(
            [java, "-cp", cp, "PatchGoetyJeiConfigGuards", mode, str(work)],
            check=False,
        )
        if check_only or res.returncode != 0:
            return res.returncode

        replacements: dict[str, bytes] = {}
        for t in CLASS_TARGETS:
            new_bytes = (work / t).read_bytes()
            if new_bytes != originals[t]:
                replacements[t] = new_bytes
        if replacements:
            rewrite_jar_atomic(jar_path, replacements)
        return 0


def self_test(src_jar: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="selftest_goety_jei_cfg_") as td:
        tdir = Path(td)
        a = tdir / "run_a.jar"
        b = tdir / "run_b.jar"
        shutil.copy2(src_jar, a)
        shutil.copy2(src_jar, b)
        rc_neg = process_jar(a, True)
        rc1 = process_jar(a, False)
        sha1 = sha256_file(a)
        chk1 = process_jar(a, True)
        rc2 = process_jar(a, False)
        sha2 = sha256_file(a)
        rcb = process_jar(b, False)
        shab = sha256_file(b)
        verify_zip_integrity(a)
        neg_ok = rc_neg == 1
        idem = sha1 == sha2
        det = sha1 == shab
        print(
            f"NEG={neg_ok}(rc={rc_neg}) rc1={rc1} chk1={chk1} rc2={rc2} rcb={rcb} "
            f"IDEM={idem} DET={det} sha={sha1}"
        )
        return 0 if (neg_ok and rc1 == 0 and chk1 == 0 and rc2 == 0 and rcb == 0 and idem and det) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--apply", action="store_true")
    grp.add_argument("--self-test", action="store_true")
    ap.add_argument("target", type=Path, help="Path to goety-3.2.3.jar or mods folder")
    args = ap.parse_args()
    jar_path = _resolve_jar(args.target)
    if args.self_test:
        return self_test(jar_path)
    return process_jar(jar_path, args.check)


if __name__ == "__main__":
    raise SystemExit(main())
