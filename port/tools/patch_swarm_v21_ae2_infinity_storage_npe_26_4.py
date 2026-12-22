#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for AE2-Suite-26.4.jar
extendedae_plus InfinityStorageManager null HolderLookup$Provider fix (P0).

Root cause:
  `com.extendedae_plus.util.storage.InfinityStorageManager` defines its MC 26.4
  `SavedDataType` codec via `Codec.xmap(lambda$static$0, lambda$static$1)` which
  pass literal `null` as `HolderLookup$Provider` into `readNbt(CompoundTag,
  HolderLookup$Provider)` and `save(CompoundTag, HolderLookup$Provider)`.
  During world save, `save()` passes that `null` provider into
  `InfinityDataStorage.serializeNBT(null)` -> `AEKey.toTagGeneric(...)`, causing
  NullPointerException / Infinity Cell data loss.

Fix (ClassWriter.COMPUTE_MAXS + explicit FrameNodes):
  1. Adds `private static HolderLookup$Provider oalgo$resolveProvider(
     HolderLookup$Provider)` returning:
       a) `provider` unchanged when non-null,
       b) `ServerLifecycleHooks.getCurrentServer().registryAccess()` when a
          server is active (full live `RegistryAccess$Frozen` for lossless
          Infinity Cell serialization/deserialization),
       c) `RegistryAccess.EMPTY` as a non-null fallback.
  2. Patches `lambda$static$0`, `lambda$static$1`, `readNbt`, and `save` to
     resolve `HolderLookup$Provider` through `oalgo$resolveProvider`.

Strict bytecode precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

TARGET_CLASS = "com/extendedae_plus/util/storage/InfinityStorageManager.class"

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;

public final class V21Ae2InfinityStorageNpePatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String OWNER = "com/extendedae_plus/util/storage/InfinityStorageManager";
    static final String HLP = "net/minecraft/core/HolderLookup$Provider";
    static final String HLP_DESC = "L" + HLP + ";";
    static final String TAG_DESC = "Lnet/minecraft/nbt/CompoundTag;";
    static final String OWN_DESC = "L" + OWNER + ";";
    static final String RESOLVE_NAME = "oalgo$resolveProvider";
    static final String RESOLVE_DESC = "(" + HLP_DESC + ")" + HLP_DESC;

    static final String SLH = "net/neoforged/neoforge/server/ServerLifecycleHooks";
    static final String SRV = "net/minecraft/server/MinecraftServer";
    static final String REG_ACCESS = "net/minecraft/core/RegistryAccess";
    static final String REG_FROZEN = "net/minecraft/core/RegistryAccess$Frozen";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    static boolean callsResolve(MethodNode mn) {
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && OWNER.equals(mi.owner)
                    && RESOLVE_NAME.equals(mi.name)
                    && RESOLVE_DESC.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    static AbstractInsnNode findNullBeforeCall(MethodNode mn, int callOp, String targetName, String targetDesc) {
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn.getOpcode() == Opcodes.ACONST_NULL) {
                AbstractInsnNode next = insn.getNext();
                if (next instanceof MethodInsnNode mi
                        && mi.getOpcode() == callOp
                        && OWNER.equals(mi.owner)
                        && targetName.equals(mi.name)
                        && targetDesc.equals(mi.desc)) {
                    return insn;
                }
            }
        }
        return null;
    }

    static MethodNode buildResolveProvider() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            RESOLVE_NAME,
            RESOLVE_DESC,
            null,
            null
        );
        InsnList il = mn.instructions;
        LabelNode lNull = new LabelNode();
        LabelNode lFallback = new LabelNode();

        // if (p != null) return p;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));

        // MinecraftServer srv = ServerLifecycleHooks.getCurrentServer();
        il.add(lNull);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { HLP }, 0, new Object[] {}));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLH, "getCurrentServer", "()L" + SRV + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));

        // RegistryAccess$Frozen ra = srv.registryAccess(); if (ra != null) return ra;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SRV, "registryAccess", "()L" + REG_FROZEN + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));

        // return RegistryAccess.EMPTY;
        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { HLP, SRV }, 0, new Object[] {}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, REG_ACCESS, "EMPTY", "L" + REG_FROZEN + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));

        return mn;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = "--check".equals(args[0]);
        Path clsPath = Path.of(args[1]);
        if (!Files.exists(clsPath)) {
            System.err.println("PRECOND_FAIL: missing " + clsPath);
            System.exit(RC_PRECOND_FAIL);
        }

        byte[] origBytes = Files.readAllBytes(clsPath);
        ClassReader cr = new ClassReader(origBytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if (!OWNER.equals(cn.name)) {
            System.err.println("PRECOND_FAIL: unexpected class " + cn.name);
            System.exit(RC_PRECOND_FAIL);
        }

        String saveDesc = "(" + TAG_DESC + HLP_DESC + ")" + TAG_DESC;
        String readDesc = "(" + TAG_DESC + HLP_DESC + ")" + OWN_DESC;

        MethodNode mSave = findMethod(cn, "save", saveDesc);
        MethodNode mRead = findMethod(cn, "readNbt", readDesc);
        MethodNode mLam0 = findMethod(cn, "lambda$static$0", "(" + TAG_DESC + ")" + OWN_DESC);
        MethodNode mLam1 = findMethod(cn, "lambda$static$1", "(" + OWN_DESC + ")" + TAG_DESC);

        if (mSave == null || mRead == null || mLam0 == null || mLam1 == null) {
            System.err.println("PRECOND_FAIL: missing expected methods on InfinityStorageManager");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean hasHelper = findMethod(cn, RESOLVE_NAME, RESOLVE_DESC) != null;
        boolean allPatched = hasHelper
            && callsResolve(mSave)
            && callsResolve(mRead)
            && callsResolve(mLam0)
            && callsResolve(mLam1);

        if (allPatched) {
            System.out.println("ALREADY_PATCHED: InfinityStorageManager HolderLookup$Provider guard present");
            System.exit(RC_OK);
        }

        AbstractInsnNode null0 = findNullBeforeCall(mLam0, Opcodes.INVOKESTATIC, "readNbt", readDesc);
        AbstractInsnNode null1 = findNullBeforeCall(mLam1, Opcodes.INVOKEVIRTUAL, "save", saveDesc);

        if (hasHelper || callsResolve(mSave) || callsResolve(mRead) || callsResolve(mLam0) || callsResolve(mLam1)
                || null0 == null || null1 == null) {
            System.err.println("PRECOND_FAIL: unexpected InfinityStorageManager state");
            System.exit(RC_PRECOND_FAIL);
        }

        if (checkOnly) {
            System.out.println("NEEDS_PATCH: InfinityStorageManager passes null HolderLookup$Provider in SavedDataType codec");
            System.exit(RC_NEEDS_PATCH);
        }

        // 1. Patch lambda$static$0 and lambda$static$1: insert oalgo$resolveProvider right after ACONST_NULL
        mLam0.instructions.insert(
            null0,
            new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, RESOLVE_NAME, RESOLVE_DESC, false)
        );
        mLam1.instructions.insert(
            null1,
            new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, RESOLVE_NAME, RESOLVE_DESC, false)
        );

        // 2. Guard save(CompoundTag, HolderLookup$Provider) param slot 2
        InsnList saveGuard = new InsnList();
        saveGuard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        saveGuard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, RESOLVE_NAME, RESOLVE_DESC, false));
        saveGuard.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mSave.instructions.insert(saveGuard);

        // 3. Guard readNbt(CompoundTag, HolderLookup$Provider) param slot 1
        InsnList readGuard = new InsnList();
        readGuard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        readGuard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, RESOLVE_NAME, RESOLVE_DESC, false));
        readGuard.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mRead.instructions.insert(readGuard);

        // 4. Add oalgo$resolveProvider helper
        cn.methods.add(buildResolveProvider());

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(clsPath, cw.toByteArray());
        System.out.println("PATCHED: InfinityStorageManager.{lambda$static$0,lambda$static$1,readNbt,save} + oalgo$resolveProvider");
        System.exit(RC_OK);
    }
}
'''


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_asm_jars() -> list[pathlib.Path]:
    env_cp = os.environ.get("OALGO_ASM_CP")
    if env_cp:
        jars = [pathlib.Path(p) for p in env_cp.split(os.pathsep) if p]
        if jars and all(p.exists() for p in jars):
            return jars
    search_roots = [
        pathlib.Path(r"C:\oalgocraft\tools\asm"),
        pathlib.Path(r"C:\oalgocraft\_tools\asm"),
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
        pathlib.Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm",
        pathlib.Path(r"C:\oalgocraft\servers\oalgocraft-26.4\libraries\org\ow2\asm"),
        pathlib.Path(r"C:\oalgocraft\prism\libraries\org\ow2\asm"),
    ]
    needed = ("asm-9.", "asm-tree-9.")
    found: dict[str, pathlib.Path] = {}
    for root in search_roots:
        if not root.exists():
            continue
        for p in sorted(root.rglob("*.jar"), reverse=True):
            name = p.name
            if "sources" in name or "javadoc" in name:
                continue
            for prefix in needed:
                if name.startswith(prefix) and prefix not in found:
                    found[prefix] = p
        if len(found) == len(needed):
            break
    if len(found) != len(needed):
        raise RuntimeError(
            "OW2 ASM 9.x jars (asm, asm-tree) not found. Set OALGO_ASM_CP."
        )
    return [found[k] for k in needed]


def rewrite_jar_deterministic(
    jar_path: pathlib.Path, replacements: dict[str, bytes]
) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin:
        entries = sorted(zin.infolist(), key=lambda zi: zi.filename)
        with zipfile.ZipFile(tmp_jar, "w") as zout:
            for zi in entries:
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                nzi = zipfile.ZipInfo(zi.filename, date_time=ZIP_DT)
                nzi.compress_type = (
                    zipfile.ZIP_STORED
                    if zi.filename.endswith(".jar") or zi.is_dir()
                    else zipfile.ZIP_DEFLATED
                )
                nzi.external_attr = zi.external_attr
                zout.writestr(nzi, data)
    os.replace(tmp_jar, jar_path)


def run_patcher(jar_path: pathlib.Path, check_only: bool) -> int:
    if not jar_path.exists():
        print(f"PRECOND_FAIL: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"PRECOND_FAIL: {TARGET_CLASS} missing in {jar_path}", file=sys.stderr)
            return 2
        orig_bytes = zf.read(TARGET_CLASS)

    asm_jars = find_asm_jars()
    cp = os.pathsep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="oalgo_ae2_inf_") as td:
        tdir = pathlib.Path(td)
        java_src = tdir / "V21Ae2InfinityStorageNpePatcher.java"
        java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")

        cls_file = tdir / "InfinityStorageManager.class"
        cls_file.write_bytes(orig_bytes)

        c_res = subprocess.run(
            ["javac", "-cp", cp, "-d", str(tdir), str(java_src)],
            capture_output=True,
            text=True,
        )
        if c_res.returncode != 0:
            print("javac failed:\n" + c_res.stderr, file=sys.stderr)
            return 2

        run_cp = f"{tdir}{os.pathsep}{cp}"
        mode_flag = "--check" if check_only else "--apply"
        r_res = subprocess.run(
            ["java", "-cp", run_cp, "V21Ae2InfinityStorageNpePatcher", mode_flag, str(cls_file)],
            capture_output=True,
            text=True,
        )
        if r_res.stdout:
            print(r_res.stdout.strip())
        if r_res.stderr:
            print(r_res.stderr.strip(), file=sys.stderr)
        if r_res.returncode != 0:
            return r_res.returncode

        if not check_only:
            new_bytes = cls_file.read_bytes()
            if new_bytes != orig_bytes:
                rewrite_jar_deterministic(jar_path, {TARGET_CLASS: new_bytes})
                print(f"SHA256: {sha256_file(jar_path)}  ({jar_path.stat().st_size} bytes)")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("jar", type=pathlib.Path, help="Path to AE2-Suite-26.4.jar")
    ap.add_argument("--check", action="store_true", help="Check status without modifying JAR")
    args = ap.parse_args()
    return run_patcher(args.jar, args.check)


if __name__ == "__main__":
    sys.exit(main())
