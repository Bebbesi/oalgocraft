#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for AE2-Suite-26.4.jar.

Fixes a Spark P1 client FPS hotspot in
`com/lhy/wcwt/helpers/WcwtToolkitHotbarState.state(Player)`:
  - `WcwtInventoryMixin` hooks `Inventory.getSelectedItem()` -> `WcwtToolkitHand.isOverrideActive(Player)`
    -> `WcwtToolkitHotbarState.isToolkitSelected(Player)` -> `getBar(Player)` -> `state(Player)`.
  - Previously `state(Player)` called `player.getData(ModAttachments.TOOLKIT_STATE)` on every
    invocation (attachment map lookup on the render/tick hot path for any player with the
    `TOOLKIT_STATE` attachment).
  - Bytecode audit confirmed `ModAttachments.TOOLKIT_STATE` is NEVER replaced via `setData`
    or removed via `removeData` anywhere in `AE2-Suite-26.4.jar`; `WcwtToolkitPlayerState` is
    allocated once per `Player` and mutated strictly in-place.
  - Adds a per-thread 1-entry `ThreadLocal<Object[]>` (`oalgo$stateCache`, storing
    `{lastPlayer, lastState}`) fast-path in `state(Player)`, invalidated whenever
    `player != cachedPlayer || player == null || player.isRemoved()`, and clearing the slot
    if `player.isRemoved()` to avoid retaining removed `Player` instances.
  - Adds marker field `private static final boolean oalgo$wcwtStateCache26`.

Invariants:
  - `cr.accept(cn, 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY.
  - Explicit `FrameNode(F_FULL, ...)` at every branch target.
  - Verifies with `CheckClassAdapter(..., true)`, `BasicVerifier`, `major <= 69`, and
    zero duplicate `(name, desc)` members.
  - Preserves `ZIP_STORED` on directories and `META-INF/jarjar/*.jar` / `META-INF/jars/*.jar`,
    strips `.SF/.RSA/.DSA/.EC` signatures, verifies ZIP integrity, and replaces atomically.

Usage:
  python port/tools/patch_ae2_wcwt_cache_26_4.py --check <jar> [--asm-dir <dir>]
  python port/tools/patch_ae2_wcwt_cache_26_4.py --apply <jar> [--asm-dir <dir>]
  python port/tools/patch_ae2_wcwt_cache_26_4.py --self-test <jar> [--asm-dir <dir>]
Exit codes: 0 up-to-date/applied, 1 pending (--check), 2 error.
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
from jar_tools import (  # noqa: E402
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

TARGET_ENTRY = "com/lhy/wcwt/helpers/WcwtToolkitHotbarState.class"
MARKER_FIELD = "oalgo$wcwtStateCache26"

JAVA_PATCHER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchWcwtStateCache implements Opcodes {
    private static final String OWNER = "com/lhy/wcwt/helpers/WcwtToolkitHotbarState";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String STATE = "com/lhy/wcwt/helpers/WcwtToolkitPlayerState";
    private static final String ATTACHMENTS = "com/lhy/wcwt/init/ModAttachments";
    private static final String MARKER = "oalgo$wcwtStateCache26";
    private static final String CACHE_FIELD = "oalgo$stateCache";

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static void verifyBytes(byte[] out) throws Exception {
        ClassReader vcr = new ClassReader(out);
        ClassNode vcn = new ClassNode();
        vcr.accept(vcn, 0);
        int major = vcn.version & 0xFFFF;
        if (major > 69) {
            throw new IllegalStateException("Class major version > 69: " + major);
        }
        Set<String> fieldKeys = new HashSet<>();
        for (FieldNode fn : vcn.fields) {
            if (!fieldKeys.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field: " + fn.name + " " + fn.desc);
            }
        }
        Set<String> methodKeys = new HashSet<>();
        for (MethodNode mn : vcn.methods) {
            if (!methodKeys.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method: " + mn.name + mn.desc);
            }
        }
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        for (MethodNode mn : vcn.methods) {
            new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        String stateDesc = "(L" + PLAYER + ";)L" + STATE + ";";
        MethodNode target = findMethod(cn, "state", stateDesc);
        if (target == null) {
            throw new IllegalStateException("Missing WcwtToolkitHotbarState.state(Player)");
        }

        boolean markerPresent = hasField(cn, MARKER);
        boolean cachePresent = hasField(cn, CACHE_FIELD);
        if (markerPresent && cachePresent) {
            System.out.println("STATUS=OK");
            return;
        }
        if (markerPresent != cachePresent) {
            throw new IllegalStateException("Partial patch state on WcwtToolkitHotbarState");
        }

        if ("--check".equals(mode)) {
            System.out.println("STATUS=PENDING");
            return;
        }

        // Add marker and ThreadLocal cache fields
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, MARKER, "Z", null, Integer.valueOf(1)));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, CACHE_FIELD, "Ljava/lang/ThreadLocal;", null, null));

        // Initialize oalgo$stateCache = new ThreadLocal() in <clinit>
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        InsnList initCache = new InsnList();
        initCache.add(new TypeInsnNode(NEW, "java/lang/ThreadLocal"));
        initCache.add(new InsnNode(DUP));
        initCache.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
        initCache.add(new FieldInsnNode(PUTSTATIC, OWNER, CACHE_FIELD, "Ljava/lang/ThreadLocal;"));
        if (clinit == null) {
            clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(initCache);
            clinit.instructions.add(new InsnNode(RETURN));
            cn.methods.add(clinit);
        } else {
            clinit.instructions.insert(initCache);
        }

        // Rewrite state(Player) with ThreadLocal 1-entry (player, state) fast-path
        target.instructions.clear();
        if (target.tryCatchBlocks != null) target.tryCatchBlocks.clear();
        if (target.localVariables != null) target.localVariables.clear();

        InsnList il = target.instructions;
        LabelNode lblHaveSlot = new LabelNode();
        LabelNode lblMiss = new LabelNode();
        LabelNode lblClear = new LabelNode();

        Object[] locals2 = new Object[] { PLAYER, "[Ljava/lang/Object;" };
        Object[] locals3 = new Object[] { PLAYER, "[Ljava/lang/Object;", STATE };

        // Object[] slot = (Object[]) oalgo$stateCache.get();
        il.add(new FieldInsnNode(GETSTATIC, OWNER, CACHE_FIELD, "Ljava/lang/ThreadLocal;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, "[Ljava/lang/Object;"));
        il.add(new VarInsnNode(ASTORE, 1));

        // if (slot == null) { slot = new Object[2]; oalgo$stateCache.set(slot); }
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNONNULL, lblHaveSlot));
        il.add(new InsnNode(ICONST_2));
        il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new FieldInsnNode(GETSTATIC, OWNER, CACHE_FIELD, "Ljava/lang/ThreadLocal;"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));

        // lblHaveSlot:
        il.add(lblHaveSlot);
        il.add(new FrameNode(F_FULL, locals2.length, locals2, 0, new Object[0]));

        // if (player != null && slot[0] == player && !player.isRemoved()) return (WcwtToolkitPlayerState) slot[1];
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lblMiss));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IF_ACMPNE, lblMiss));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, PLAYER, "isRemoved", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lblMiss));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(AALOAD));
        il.add(new TypeInsnNode(CHECKCAST, STATE));
        il.add(new InsnNode(ARETURN));

        // lblMiss:
        il.add(lblMiss);
        il.add(new FrameNode(F_FULL, locals2.length, locals2, 0, new Object[0]));

        // WcwtToolkitPlayerState st = (WcwtToolkitPlayerState) player.getData(ModAttachments.TOOLKIT_STATE);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETSTATIC, ATTACHMENTS, "TOOLKIT_STATE", "Ljava/util/function/Supplier;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, PLAYER, "getData", "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, STATE));
        il.add(new VarInsnNode(ASTORE, 2));

        // if (!player.isRemoved()) { slot[0] = player; slot[1] = st; return st; }
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, PLAYER, "isRemoved", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lblClear));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(AASTORE));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(AASTORE));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARETURN));

        // lblClear: slot[0] = null; slot[1] = null; return st;
        il.add(lblClear);
        il.add(new FrameNode(F_FULL, locals3.length, locals3, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(AASTORE));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(AASTORE));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARETURN));

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(out);
        Files.write(outPath, out);
        System.out.println("STATUS=PATCHED");
    }
}
"""


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for zi in zin.infolist():
                if is_signature_entry(zi.filename):
                    continue
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                out_zi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                out_zi.external_attr = zi.external_attr
                out_zi.create_system = zi.create_system
                out_zi.comment = zi.comment
                if (
                    zi.is_dir()
                    or zi.compress_type == zipfile.ZIP_STORED
                    or zi.filename.startswith("META-INF/jarjar/")
                    or zi.filename.startswith("META-INF/jars/")
                ):
                    out_zi.compress_type = zipfile.ZIP_STORED
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                write_zip_entry(zout, out_zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def run_patcher(mode: str, jar_path: Path, asm_cp: str) -> tuple[str, bytes | None]:
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_ENTRY not in zf.namelist():
                raise FileNotFoundError(f"Missing {TARGET_ENTRY} in {jar_path.name}")
            raw = zf.read(TARGET_ENTRY)
        in_cls = tmp / "in.class"
        out_cls = tmp / "out.class"
        in_cls.write_bytes(raw)
        src = tmp / "PatchWcwtStateCache.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")

        comp = subprocess.run(
            [javac, "-cp", asm_cp, "-d", str(tmp), str(src)],
            capture_output=True,
            text=True,
        )
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed:\n{comp.stdout}\n{comp.stderr}")

        run = subprocess.run(
            [java, "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchWcwtStateCache", mode, str(in_cls), str(out_cls)],
            capture_output=True,
            text=True,
        )
        if run.returncode != 0:
            raise RuntimeError(f"java failed:\n{run.stdout}\n{run.stderr}")

        status = ""
        for line in run.stdout.splitlines():
            if line.startswith("STATUS="):
                status = line.split("=", 1)[1].strip()
        if status == "PATCHED":
            return status, out_cls.read_bytes()
        return status, None


def self_test(jar_path: Path, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory() as td:
        a = Path(td) / "a.jar"
        b = Path(td) / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)

        st1, patched1 = run_patcher("--apply", a, asm_cp)
        if patched1 is not None:
            rewrite_jar(a, {TARGET_ENTRY: patched1})
        h1 = sha256_file(a)

        st_chk, _ = run_patcher("--check", a, asm_cp)
        st2, patched2 = run_patcher("--apply", a, asm_cp)
        idempotent = st_chk == "OK" and st2 == "OK" and patched2 is None and sha256_file(a) == h1

        _, patched_b = run_patcher("--apply", b, asm_cp)
        if patched_b is not None:
            rewrite_jar(b, {TARGET_ENTRY: patched_b})
        deterministic = sha256_file(b) == h1

        print(f"SELF_TEST: first={st1} idempotent={idempotent} deterministic={deterministic} sha256={h1}")
        return 0 if (idempotent and deterministic) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    grp = parser.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--apply", action="store_true")
    grp.add_argument("--self-test", action="store_true")
    parser.add_argument("--asm-dir", default=None)
    parser.add_argument("jar", type=Path)
    args = parser.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_classpath(args.asm_dir)
        if args.self_test:
            return self_test(args.jar, asm_cp)
        if args.check:
            status, _ = run_patcher("--check", args.jar, asm_cp)
            print(f"{status}: {args.jar.name}")
            return 0 if status == "OK" else 1
        status, patched = run_patcher("--apply", args.jar, asm_cp)
        if patched is not None:
            rewrite_jar(args.jar, {TARGET_ENTRY: patched})
            print(f"PATCHED: {args.jar.name} sha256={sha256_file(args.jar)}")
        else:
            print(f"OK (unchanged): {args.jar.name} sha256={sha256_file(args.jar)}")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
