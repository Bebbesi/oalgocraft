#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Supplementaries-Suite-26.4.jar (Wave 4 Slice 14).

Fixes 2 verified runtime bugs across Supplementaries and Moonlight:
  1. net/mehvahdjukaar/supplementaries/common/block/fire_behaviors/SimpleProjectileBehavior.createEntity:
     Adds a null-check immediately after EntityType.create(...) before calling
     projectile.setDeltaMovement(...), returning null cleanly when creation fails.
     Both callers (GenericProjectileBehavior.calculateBallisticData and fireInner) already
     check for null.
  2. net/mehvahdjukaar/moonlight/api/fluids/SoftFluidTank$2.decode:
     Removes the unconditional DataResult.getOrThrow().getFirst() call (which turned invalid,
     removed, or legacy soft fluid NBT into an uncaught IllegalStateException on BlockEntity/chunk
     load) and extracts the decoded inner Pair directly inside lambda$decode$1 via DataResult.map,
     preserving DFU DataResult error and partial-error semantics.

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS (no automatic frame
recomputation), explicit Opcodes.F_NEW frames, CheckClassAdapter, BasicVerifier, and fixed
ZIP timestamps with atomic replace.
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
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Supplementaries-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "net/mehvahdjukaar/supplementaries/common/block/fire_behaviors/SimpleProjectileBehavior.class",
    "net/mehvahdjukaar/moonlight/api/fluids/SoftFluidTank$2.class",
)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchW4S14Supp {
    static final String MARKER = "oalgo$W4S14";

    static final String[] TARGETS = {
        "net/mehvahdjukaar/supplementaries/common/block/fire_behaviors/SimpleProjectileBehavior.class",
        "net/mehvahdjukaar/moonlight/api/fluids/SoftFluidTank$2.class"
    };

    static void addMarker(ClassNode cn) {
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            MARKER, "Z", null, Boolean.TRUE));
    }

    static boolean hasMarker(ClassNode cn) {
        for (FieldNode f : cn.fields) {
            if (MARKER.equals(f.name) && "Z".equals(f.desc)) return true;
        }
        return false;
    }

    static void verifyClass(byte[] bytes, String name) {
        ClassNode vn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(vn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
                a.analyze(vn.name, mn);
            } catch (AnalyzerException e) {
                throw new RuntimeException("BasicVerifier failed in " + name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, cn.name);
        return out;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new RuntimeException("Missing method " + cn.name + "." + name + desc);
    }

    // 1. SimpleProjectileBehavior.createEntity: guard EntityType.create returning null
    static boolean patchSimpleProjectile(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(
            cn,
            "createEntity",
            "(Lnet/minecraft/world/item/ItemStack;Lnet/mehvahdjukaar/supplementaries/common/utils/fake_level/IEntityInterceptFakeLevel;Lnet/minecraft/world/phys/Vec3;)Lnet/minecraft/world/entity/Entity;"
        );
        VarInsnNode storeProj = null;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof TypeInsnNode ti
                && ti.getOpcode() == Opcodes.CHECKCAST
                && ti.desc.equals("net/minecraft/world/entity/projectile/Projectile")) {
                AbstractInsnNode next = ti.getNext();
                while (next != null && (next instanceof LineNumberNode || next instanceof LabelNode)) {
                    next = next.getNext();
                }
                if (next instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 4) {
                    storeProj = vi;
                    break;
                }
            }
        }
        if (storeProj == null) {
            throw new RuntimeException("SimpleProjectileBehavior.createEntity pattern mismatch");
        }
        InsnList guard = new InsnList();
        LabelNode notNull = new LabelNode();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, notNull));
        guard.add(new InsnNode(Opcodes.ACONST_NULL));
        guard.add(new InsnNode(Opcodes.ARETURN));
        guard.add(notNull);
        guard.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
            cn.name,
            "net/minecraft/world/item/ItemStack",
            "net/mehvahdjukaar/supplementaries/common/utils/fake_level/IEntityInterceptFakeLevel",
            "net/minecraft/world/phys/Vec3",
            "net/minecraft/world/entity/projectile/Projectile"
        }, 0, new Object[]{}));
        mn.instructions.insert(storeProj, guard);
        addMarker(cn);
        return true;
    }

    // 2. SoftFluidTank$2.decode: eliminate DataResult.getOrThrow().getFirst()
    // lambda$decode$1(Pair ignored, Optional getterOpt, Pair outer) reads inner from outer.getFirst().
    static boolean patchSoftFluidTank2(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode decode = findMethod(
            cn,
            "decode",
            "(Lcom/mojang/serialization/DynamicOps;Ljava/lang/Object;)Lcom/mojang/serialization/DataResult;"
        );
        AbstractInsnNode[] insns = decode.instructions.toArray();
        int startIdx = -1, endIdx = -1;
        for (int i = 0; i < insns.length; i++) {
            if (insns[i] instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 5
                && i + 1 < insns.length && insns[i + 1] instanceof MethodInsnNode mi
                && mi.owner.equals("com/mojang/serialization/DataResult") && mi.name.equals("getOrThrow")) {
                startIdx = i;
            }
            if (startIdx != -1 && insns[i] instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 6) {
                endIdx = i;
                break;
            }
        }
        if (startIdx == -1 || endIdx == -1) {
            throw new RuntimeException("SoftFluidTank$2.decode pattern mismatch: " + startIdx + ".." + endIdx);
        }
        InsnList repl = new InsnList();
        repl.add(new InsnNode(Opcodes.ACONST_NULL));
        repl.add(new VarInsnNode(Opcodes.ASTORE, 6));
        decode.instructions.insertBefore(insns[startIdx], repl);
        for (int i = startIdx; i <= endIdx; i++) {
            decode.instructions.remove(insns[i]);
        }

        MethodNode lam = findMethod(
            cn,
            "lambda$decode$1",
            "(Lcom/mojang/datafixers/util/Pair;Ljava/util/Optional;Lcom/mojang/datafixers/util/Pair;)Lcom/mojang/datafixers/util/Pair;"
        );
        lam.instructions.clear();
        lam.tryCatchBlocks.clear();
        lam.localVariables = null;
        InsnList il = new InsnList();
        // Pair inner = (Pair) outer.getFirst();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getFirst", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/mojang/datafixers/util/Pair"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // SoftFluidTank.create((SoftFluidStack) inner.getFirst(), ((Integer) inner.getSecond()).intValue(), (HolderGetter) getterOpt.get())
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getFirst", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/mehvahdjukaar/moonlight/api/fluids/SoftFluidStack"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getSecond", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/HolderGetter"));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            "net/mehvahdjukaar/moonlight/api/fluids/SoftFluidTank",
            "create",
            "(Lnet/mehvahdjukaar/moonlight/api/fluids/SoftFluidStack;ILnet/minecraft/core/HolderGetter;)Lnet/mehvahdjukaar/moonlight/api/fluids/SoftFluidTank;",
            false
        ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getSecond", "()Ljava/lang/Object;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/mojang/datafixers/util/Pair", "of", "(Ljava/lang/Object;Ljava/lang/Object;)Lcom/mojang/datafixers/util/Pair;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        lam.instructions.add(il);
        addMarker(cn);
        return true;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path jarPath = Paths.get(args[1]);
        Path outDir = args.length > 2 ? Paths.get(args[2]) : null;
        int needs = 0;
        List<String> pending = new ArrayList<>();
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String entry : TARGETS) {
                ZipEntry ze = zf.getEntry(entry);
                if (ze == null) throw new RuntimeException("Missing entry: " + entry);
                byte[] bytes;
                try (InputStream is = zf.getInputStream(ze)) { bytes = is.readAllBytes(); }
                ClassNode cn = new ClassNode();
                new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
                if (mode.equals("check")) {
                    if (!hasMarker(cn)) {
                        needs++;
                        pending.add(entry);
                    }
                    continue;
                }
                boolean changed = switch (entry) {
                    case "net/mehvahdjukaar/supplementaries/common/block/fire_behaviors/SimpleProjectileBehavior.class" -> patchSimpleProjectile(cn);
                    case "net/mehvahdjukaar/moonlight/api/fluids/SoftFluidTank$2.class" -> patchSoftFluidTank2(cn);
                    default -> throw new RuntimeException("Unexpected target: " + entry);
                };
                if (changed) {
                    byte[] out = writeAndVerify(cn);
                    Path target = outDir.resolve(entry);
                    Files.createDirectories(target.getParent());
                    Files.write(target, out);
                    needs++;
                    pending.add(entry);
                }
            }
        }
        if (mode.equals("check")) {
            if (needs > 0) {
                System.out.println("PENDING=" + needs + " " + String.join(",", pending));
                System.exit(1);
            }
            System.out.println("ALL_PATCHED=" + TARGETS.length);
        } else {
            System.out.println("PATCHED=" + needs + " " + String.join(",", pending));
        }
    }
}
"""


def _run_java_patcher(jar_path: Path, mode: str) -> tuple[int, str, dict[str, bytes]]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="w4_s14_supp_") as td:
        wd = Path(td)
        src = wd / "PatchW4S14Supp.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        out_dir = wd / "out"
        out_dir.mkdir()
        comp = subprocess.run(
            [javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(wd), str(src)],
            capture_output=True, text=True, encoding="utf-8",
        )
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed:\n{comp.stderr}\n{comp.stdout}")
        cmd = [java, "-cp", f"{wd};{asm_cp}", "PatchW4S14Supp", mode, str(jar_path)]
        if mode == "apply":
            cmd.append(str(out_dir))
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        reps: dict[str, bytes] = {}
        if mode == "apply":
            if res.returncode != 0:
                raise RuntimeError(f"java patcher failed:\n{res.stderr}\n{res.stdout}")
            for p in out_dir.rglob("*.class"):
                reps[p.relative_to(out_dir).as_posix()] = p.read_bytes()
        elif res.returncode not in (0, 1):
            raise RuntimeError(f"java check failed:\n{res.stderr}\n{res.stdout}")
        elif "Missing entry:" in (res.stderr + res.stdout):
            raise RuntimeError((res.stderr + res.stdout).strip())
        return res.returncode, (res.stdout + res.stderr).strip(), reps


def check_jar(jar_path: Path) -> tuple[bool, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        missing = [t for t in TARGET_CLASSES if t not in names]
        if missing:
            raise RuntimeError(f"Missing target classes in {jar_path}: {missing}")
    rc, msg, _ = _run_java_patcher(jar_path, "check")
    if rc == 0:
        return True, f"PATCHED {jar_path.name} ({msg})"
    return False, f"NEEDS_PATCH {jar_path.name} ({msg})"


def apply_jar(jar_path: Path) -> tuple[str, str]:
    ok, msg = check_jar(jar_path)
    if ok:
        return "ALREADY_PATCHED", msg
    _, asm_msg, reps = _run_java_patcher(jar_path, "apply")
    tmp = jar_path.with_name(jar_path.name + ".w4s14.tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    raise RuntimeError(f"Duplicate entry in {jar_path.name}: {info.filename}")
                seen.add(info.filename)
                data = reps.get(info.filename)
                replaced = data is not None
                if not replaced:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME if replaced else info.date_time)
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                zi.compress_type = (
                    zipfile.ZIP_STORED
                    if (info.filename.endswith(".jar") or info.is_dir())
                    else zipfile.ZIP_DEFLATED
                )
                zout.writestr(zi, data)
        verify_zip_integrity(tmp)
        with zipfile.ZipFile(tmp, "r") as zchk:
            bad_jij = [
                zi.filename for zi in zchk.infolist()
                if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED
            ]
            if bad_jij:
                raise RuntimeError(f"Bad JiJ compression: {bad_jij}")
            if len(zchk.namelist()) != len(set(zchk.namelist())):
                raise RuntimeError("Duplicate zip entries produced")
        atomic_replace(tmp, jar_path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
    return "PATCHED", asm_msg


def self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="w4_s14_supp_st_") as td:
        wd = Path(td)
        a = wd / "a.jar"
        b = wd / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        r1, m1 = apply_jar(a)
        h1 = sha256_file(a)
        r1_idem, _ = apply_jar(a)
        h1_idem = sha256_file(a)
        idem = (r1_idem == "ALREADY_PATCHED") and (h1 == h1_idem)
        apply_jar(b)
        h2 = sha256_file(b)
        det = h1 == h2
        ok, cm = check_jar(a)
        verify_zip_integrity(a)
        with zipfile.ZipFile(a, "r") as zf:
            dups = len(zf.namelist()) - len(set(zf.namelist()))
            bad_jij = [
                zi.filename for zi in zf.infolist()
                if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED
            ]
        neg = wd / "neg.jar"
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            check_jar(neg)
        except RuntimeError:
            neg_ok = True
        print(
            f"SELF_TEST r1={r1} ({m1}) check={ok} ({cm}) "
            f"IDEM={idem} DET={det} NEG={neg_ok} testzip=None dups={dups} bad_jij={bad_jij} sha256={h1[:12]}"
        )
        if not (idem and det and neg_ok and ok and dups == 0 and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(args.jar)
        return 0
    if args.check:
        ok, msg = check_jar(args.jar)
        print(f"CHECK {msg}")
        return 0 if ok else 1
    st, msg = apply_jar(args.jar)
    print(f"APPLY {args.jar.name}: {st} ({msg}) sha256={sha256_file(args.jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
