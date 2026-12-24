#!/usr/bin/env python3
"""Make Registrate's AbstractRegistrate and CreateRegistrate thread-safe during parallel mod construction.

Fixes intermittent P0 lost-registration race (#3178 / #3183: `Unknown registry key in minecraft:item:
create:schematicannon`) caused by 20+ Create addons inside Create-Suite-26.4.jar concurrently invoking
Create.registrate() during NeoForge's parallel ModWorkManager mod construction while AbstractRegistrate
uses an unsynchronized shared `currentName` field and unsynchronized Guava HashBasedTable/HashMultimap.

Targets in Create-Suite-26.4.jar:
  1. META-INF/jarjar/Registrate-MC26.4-1.6.0+nknown.jar -> com/tterrag/registrate/AbstractRegistrate.class:
     - Adds `private final ThreadLocal<String> oalgo$currentNameTl` initialized in `<init>(String)`.
     - Rewrites `object(String)` and `currentName()` to store/load per-thread via `oalgo$currentNameTl`.
     - Adds `ACC_SYNCHRONIZED` to all methods reading/mutating `registrations`, `registerCallbacks`,
       `afterRegisterCallbacks`, `completedRegistrations`, `datagensByEntry`, `datagens`, and
       `creativeModeTabModifiers`.
  2. com/simibubi/create/foundation/data/CreateRegistrate.class:
     - Adds `ACC_SYNCHRONIZED` to `accept(...)`.

Uses OW2 ASM 9.x ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS (zero StackMapTable changes).
Deterministic, idempotent, preserves ZIP_STORED on all META-INF/jarjar/*.jar entries.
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

JIJ_REGISTRATE = "META-INF/jarjar/Registrate-MC26.4-1.6.0+nknown.jar"
ABS_REG_ENTRY = "com/tterrag/registrate/AbstractRegistrate.class"
CREATE_REG_ENTRY = "com/simibubi/create/foundation/data/CreateRegistrate.class"

PATCHER_JAVA = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class RegistrateThreadSafePatcher {
    private static final String ABS_REG = "com/tterrag/registrate/AbstractRegistrate";
    private static final String TL_FIELD = "oalgo$currentNameTl";
    private static final String TL_DESC = "Ljava/lang/ThreadLocal;";
    private static final String MARKER = "oalgo$registrateThreadSafe";

    private static final Set<String> SYNC_METHODS = Set.of(
        "accept",
        "addRegisterCallback",
        "onRegister",
        "onRegisterLate",
        "get",
        "getOptional",
        "getAll",
        "getRegistration",
        "isRegistered",
        "setDataGenerator",
        "addDataGenerator",
        "modifyCreativeTab",
        "onBuildCreativeModeTabContents",
        "registerEventListeners"
    );

    private static boolean hasField(ClassNode cn, String name) {
        if (cn.fields == null) return false;
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                MARKER, "Z", null, 1));
        }
    }

    private static boolean isAbsRegPatched(ClassNode cn) {
        if (!hasField(cn, MARKER) || !hasField(cn, TL_FIELD)) return false;
        for (MethodNode mn : cn.methods) {
            if (SYNC_METHODS.contains(mn.name) && (mn.access & Opcodes.ACC_STATIC) == 0 && (mn.access & Opcodes.ACC_SYNCHRONIZED) == 0) {
                return false;
            }
            if ("currentName".equals(mn.name) && "()Ljava/lang/String;".equals(mn.desc)) {
                boolean usesTl = false;
                for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in instanceof FieldInsnNode fi && TL_FIELD.equals(fi.name)) usesTl = true;
                }
                if (!usesTl) return false;
            }
            if ("object".equals(mn.name) && "(Ljava/lang/String;)Lcom/tterrag/registrate/AbstractRegistrate;".equals(mn.desc)) {
                boolean usesTl = false;
                for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in instanceof FieldInsnNode fi && TL_FIELD.equals(fi.name)) usesTl = true;
                }
                if (!usesTl) return false;
            }
        }
        return true;
    }

    private static boolean patchAbsReg(ClassNode cn) {
        if (isAbsRegPatched(cn)) return false;

        if (!hasField(cn, TL_FIELD)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                TL_FIELD, TL_DESC, null, null));
        }

        // 1. Initialize oalgo$currentNameTl in <init>(String) right after super.<init>()
        boolean ctorPatched = false;
        for (MethodNode mn : cn.methods) {
            if ("<init>".equals(mn.name) && "(Ljava/lang/String;)V".equals(mn.desc)) {
                for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKESPECIAL
                            && "java/lang/Object".equals(mi.owner)
                            && "<init>".equals(mi.name)) {
                        InsnList initTl = new InsnList();
                        initTl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        initTl.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
                        initTl.add(new InsnNode(Opcodes.DUP));
                        initTl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
                        initTl.add(new FieldInsnNode(Opcodes.PUTFIELD, ABS_REG, TL_FIELD, TL_DESC));
                        mn.instructions.insert(mi, initTl);
                        ctorPatched = true;
                        break;
                    }
                }
            }
        }
        if (!ctorPatched) throw new IllegalStateException("Could not find Object.<init> in AbstractRegistrate.<init>");

        // 2. Rewrite currentName() to read oalgo$currentNameTl.get()
        boolean cnPatched = false;
        for (MethodNode mn : cn.methods) {
            if ("currentName".equals(mn.name) && "()Ljava/lang/String;".equals(mn.desc)) {
                for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in instanceof FieldInsnNode fi
                            && fi.getOpcode() == Opcodes.GETFIELD
                            && ABS_REG.equals(fi.owner)
                            && "currentName".equals(fi.name)) {
                        InsnList repl = new InsnList();
                        repl.add(new FieldInsnNode(Opcodes.GETFIELD, ABS_REG, TL_FIELD, TL_DESC));
                        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
                        repl.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
                        mn.instructions.insert(fi, repl);
                        mn.instructions.remove(fi);
                        cnPatched = true;
                        break;
                    }
                }
            }
        }
        if (!cnPatched) throw new IllegalStateException("Could not patch AbstractRegistrate.currentName()");

        // 3. Rewrite object(String) to write oalgo$currentNameTl.set(name)
        boolean objPatched = false;
        for (MethodNode mn : cn.methods) {
            if ("object".equals(mn.name) && "(Ljava/lang/String;)Lcom/tterrag/registrate/AbstractRegistrate;".equals(mn.desc)) {
                for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                    if (in instanceof FieldInsnNode fi
                            && fi.getOpcode() == Opcodes.PUTFIELD
                            && ABS_REG.equals(fi.owner)
                            && "currentName".equals(fi.name)) {
                        // Stack before PUTFIELD: [this, name] -> swap -> [name, this] -> getfield tl -> [name, tl] -> swap -> [tl, name] -> invokevirtual set
                        InsnList repl = new InsnList();
                        repl.add(new InsnNode(Opcodes.SWAP));
                        repl.add(new FieldInsnNode(Opcodes.GETFIELD, ABS_REG, TL_FIELD, TL_DESC));
                        repl.add(new InsnNode(Opcodes.SWAP));
                        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
                        mn.instructions.insert(fi, repl);
                        mn.instructions.remove(fi);
                        objPatched = true;
                        break;
                    }
                }
            }
        }
        if (!objPatched) throw new IllegalStateException("Could not patch AbstractRegistrate.object(String)");

        // 4. Add ACC_SYNCHRONIZED to all registration/callback methods
        for (MethodNode mn : cn.methods) {
            if (SYNC_METHODS.contains(mn.name) && (mn.access & Opcodes.ACC_STATIC) == 0) {
                mn.access |= Opcodes.ACC_SYNCHRONIZED;
            }
        }

        addMarker(cn);
        return true;
    }

    private static boolean isCreateRegPatched(ClassNode cn) {
        if (!hasField(cn, MARKER)) return false;
        for (MethodNode mn : cn.methods) {
            if ("accept".equals(mn.name) && (mn.access & Opcodes.ACC_SYNCHRONIZED) == 0) {
                return false;
            }
        }
        return true;
    }

    private static boolean patchCreateReg(ClassNode cn) {
        if (isCreateRegPatched(cn)) return false;
        boolean found = false;
        for (MethodNode mn : cn.methods) {
            if ("accept".equals(mn.name)) {
                mn.access |= Opcodes.ACC_SYNCHRONIZED;
                found = true;
            }
        }
        if (!found) throw new IllegalStateException("Could not find CreateRegistrate.accept");
        addMarker(cn);
        return true;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // check | apply
        String kind = args[1]; // absreg | createreg
        Path inPath = Path.of(args[2]);
        Path outPath = args.length > 3 ? Path.of(args[3]) : inPath;

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if ("check".equals(mode)) {
            boolean ok = "absreg".equals(kind) ? isAbsRegPatched(cn) : isCreateRegPatched(cn);
            System.exit(ok ? 0 : 1);
            return;
        }

        boolean changed = "absreg".equals(kind) ? patchAbsReg(cn) : patchCreateReg(cn);
        if (!changed) {
            if (!inPath.equals(outPath)) Files.write(outPath, raw);
            System.exit(0);
            return;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
    }
}
"""


def find_jdk_tool(name: str) -> str:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        for cand in (Path(java_home) / "bin" / name, Path(java_home) / "bin" / f"{name}.exe"):
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate JDK tool: {name}")


def find_asm_classpath() -> str:
    root = Path(os.environ.get("GRADLE_USER_HOME", Path.home() / ".gradle")) / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    asm = next((p for p in sorted(root.rglob("asm-9.*.jar"), reverse=True)
                if not any(k in p.name for k in ("sources", "javadoc", "tree", "util", "analysis", "commons"))), None)
    tree = next((p for p in sorted(root.rglob("asm-tree-9.*.jar"), reverse=True)
                 if not any(k in p.name for k in ("sources", "javadoc"))), None)
    if not asm or not tree:
        raise FileNotFoundError("Could not locate OW2 ASM 9.x jars in Gradle cache")
    return f"{asm}{os.pathsep}{tree}"


def check_or_apply(jar_path: Path, apply_mode: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if JIJ_REGISTRATE not in names:
            print(f"ERROR: Not a Registrate-bundling JAR; missing {JIJ_REGISTRATE}", file=sys.stderr)
            return 2
        has_create_reg = CREATE_REG_ENTRY in names

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    asm_cp = find_asm_classpath()

    with tempfile.TemporaryDirectory(prefix="oalgo_registrate_ts_") as td:
        work = Path(td)
        p_java = work / "RegistrateThreadSafePatcher.java"
        p_java.write_text(PATCHER_JAVA.lstrip(), encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, "-d", str(work), str(p_java)], check=True)
        cp = f"{work}{os.pathsep}{asm_cp}"

        jij_path = work / "registrate.jar"
        creg_in = work / "CreateRegistrate.class"
        abs_in = work / "AbstractRegistrate.class"

        with zipfile.ZipFile(jar_path, "r") as zf:
            jij_path.write_bytes(zf.read(JIJ_REGISTRATE))
            if has_create_reg:
                creg_in.write_bytes(zf.read(CREATE_REG_ENTRY))

        with zipfile.ZipFile(jij_path, "r") as jzf:
            if ABS_REG_ENTRY not in jzf.namelist():
                print(f"ERROR: Missing {ABS_REG_ENTRY} inside {JIJ_REGISTRATE}", file=sys.stderr)
                return 2
            abs_in.write_bytes(jzf.read(ABS_REG_ENTRY))

        r1 = subprocess.run([java, "-cp", cp, "RegistrateThreadSafePatcher", "check", "absreg", str(abs_in)], capture_output=True, text=True)
        r2_ok = True
        if has_create_reg:
            r2 = subprocess.run([java, "-cp", cp, "RegistrateThreadSafePatcher", "check", "createreg", str(creg_in)], capture_output=True, text=True)
            r2_ok = (r2.returncode == 0)
        all_ok = (r1.returncode == 0 and r2_ok)

        if not apply_mode:
            print("PATCHED" if all_ok else "UNPATCHED")
            return 0 if all_ok else 1

        if all_ok:
            print("ALREADY_PATCHED")
            return 0

        abs_out = work / "AbstractRegistrate.patched.class"
        creg_out = work / "CreateRegistrate.patched.class"
        subprocess.run([java, "-cp", cp, "RegistrateThreadSafePatcher", "apply", "absreg", str(abs_in), str(abs_out)], check=True)
        if has_create_reg:
            subprocess.run([java, "-cp", cp, "RegistrateThreadSafePatcher", "apply", "createreg", str(creg_in), str(creg_out)], check=True)

        # Rebuild inner Registrate JiJ JAR deterministically
        jij_tmp = work / "registrate.patched.jar"
        with zipfile.ZipFile(jij_path, "r") as jin, zipfile.ZipFile(jij_tmp, "w") as jout:
            for info in jin.infolist():
                data = abs_out.read_bytes() if info.filename == ABS_REG_ENTRY else jin.read(info.filename)
                ni = zipfile.ZipInfo(info.filename, date_time=(2026, 1, 1, 0, 0, 0))
                ni.compress_type = zipfile.ZIP_STORED if info.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
                ni.external_attr = info.external_attr
                jout.writestr(ni, data)
        jij_bytes = jij_tmp.read_bytes()
        creg_bytes = creg_out.read_bytes() if has_create_reg else None

        # Rebuild outer JAR preserving ZIP_STORED on all JiJ JARs
        tmp_jar = jar_path.with_suffix(".jar.tmp")
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
            for info in zin.infolist():
                if info.filename == JIJ_REGISTRATE:
                    data = jij_bytes
                elif has_create_reg and info.filename == CREATE_REG_ENTRY:
                    data = creg_bytes
                else:
                    data = zin.read(info.filename)
                ni = zipfile.ZipInfo(info.filename, date_time=(2026, 1, 1, 0, 0, 0))
                is_jij = info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                ni.compress_type = zipfile.ZIP_STORED if (is_jij or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                ni.external_attr = info.external_attr
                zout.writestr(ni, data)

        os.replace(tmp_jar, jar_path)
        print("APPLIED")
        return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    p.add_argument("jar", type=Path)
    ns = p.parse_args(argv)
    return check_or_apply(ns.jar, apply_mode=ns.apply)


if __name__ == "__main__":
    sys.exit(main())
