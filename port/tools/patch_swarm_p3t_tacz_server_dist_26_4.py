#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for TaCZ Dedicated Server NoClassDefFoundError (#1572).

Root cause:
On a dedicated server, calling ItemStack.getDisplayName()/getHoverName() on TaCZ guns, ammo,
attachments, or gun smith tables (e.g. /give, /item replace, death messages, chat links) invokes
AbstractGunItem/AmmoItem/AttachmentItem/GunSmithTableItem.getName() -> TimelessAPI.getClient*Index(),
which unconditionally references com.tacz.guns.client.resource.ClientIndexManager -> LocalPlayer,
throwing `NoClassDefFoundError: net/minecraft/client/player/LocalPlayer`.

All Item.getName() callers already fall back cleanly to super.getName(stack) when TimelessAPI
returns Optional.empty().

Fix:
Prepend an early dist guard `if (!FMLEnvironment.getDist().isClient()) return ...;` to all 15
client-only lookup/registration methods in `com/tacz/guns/api/TimelessAPI`:
- 9 Optional-returning methods (getGunDisplay x2, getClientGunIndex, getClientAttachmentIndex,
  getClientAttachmentVariantIndex x2, getClientSlotAdapterIndex, getClientAmmoIndex,
  getClientBlockIndex) -> return Optional.empty()
- 5 Set-returning methods (getAllClientGunIndex, getAllClientAmmoIndex,
  getAllClientAttachmentIndex, getAllClientAttachmentVariantIndex,
  getAllClientSlotAdapterIndex) -> return Set.of()
- 1 void method (registerThirdPersonAnimation) -> return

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
TARGET_CLASS = "com/tacz/guns/api/TimelessAPI.class"

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public final class TaczDistPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String FML_ENV = "net/neoforged/fml/loading/FMLEnvironment";
    static final String DIST = "net/neoforged/api/distmarker/Dist";

    record TargetMethod(String name, String desc, String kind) {}

    static final List<TargetMethod> TARGETS = List.of(
        new TargetMethod("getGunDisplay", "(Lnet/minecraft/world/item/ItemStack;)Ljava/util/Optional;", "OPTIONAL"),
        new TargetMethod("getGunDisplay", "(Lnet/minecraft/resources/Identifier;Lnet/minecraft/resources/Identifier;)Ljava/util/Optional;", "OPTIONAL"),
        new TargetMethod("getClientGunIndex", "(Lnet/minecraft/resources/Identifier;)Ljava/util/Optional;", "OPTIONAL"),
        new TargetMethod("getClientAttachmentIndex", "(Lnet/minecraft/resources/Identifier;)Ljava/util/Optional;", "OPTIONAL"),
        new TargetMethod("getClientAttachmentVariantIndex", "(Lnet/minecraft/world/item/ItemStack;)Ljava/util/Optional;", "OPTIONAL"),
        new TargetMethod("getClientAttachmentVariantIndex", "(Lnet/minecraft/resources/Identifier;)Ljava/util/Optional;", "OPTIONAL"),
        new TargetMethod("getClientSlotAdapterIndex", "(Lnet/minecraft/resources/Identifier;)Ljava/util/Optional;", "OPTIONAL"),
        new TargetMethod("getClientAmmoIndex", "(Lnet/minecraft/resources/Identifier;)Ljava/util/Optional;", "OPTIONAL"),
        new TargetMethod("getClientBlockIndex", "(Lnet/minecraft/resources/Identifier;)Ljava/util/Optional;", "OPTIONAL"),
        new TargetMethod("getAllClientGunIndex", "()Ljava/util/Set;", "SET"),
        new TargetMethod("getAllClientAmmoIndex", "()Ljava/util/Set;", "SET"),
        new TargetMethod("getAllClientAttachmentIndex", "()Ljava/util/Set;", "SET"),
        new TargetMethod("getAllClientAttachmentVariantIndex", "()Ljava/util/Set;", "SET"),
        new TargetMethod("getAllClientSlotAdapterIndex", "()Ljava/util/Set;", "SET"),
        new TargetMethod("registerThirdPersonAnimation", "(Ljava/lang/String;Lcom/tacz/guns/api/client/other/IThirdPersonAnimation;)V", "VOID")
    );

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: TaczDistPatcher <check|apply> <inClass> <outClass>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inFile = Path.of(args[1]);
        Path outFile = Path.of(args[2]);
        if (!Files.exists(inFile)) {
            System.err.println("PRECOND_FAIL: missing " + inFile);
            System.exit(RC_PRECOND_FAIL);
        }
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(Files.readAllBytes(inFile)).accept(cn, 0);

        int pending = 0;
        int already = 0;
        for (TargetMethod tm : TARGETS) {
            MethodNode mn = findMethod(cn, tm.name(), tm.desc());
            if (mn == null) {
                System.err.println("PRECOND_FAIL: missing TimelessAPI." + tm.name() + tm.desc());
                System.exit(RC_PRECOND_FAIL);
            }
            if (hasDistGuard(mn)) {
                already++;
            } else {
                pending++;
                if (!checkOnly) {
                    prependDistGuard(mn, tm.kind());
                }
            }
        }

        if (pending > 0 && already > 0) {
            System.err.println("PRECOND_FAIL: partial patch state pending=" + pending + " already=" + already);
            System.exit(RC_PRECOND_FAIL);
        }

        System.out.println("METHODS_PENDING=" + pending + " METHODS_OK=" + already);
        if (pending == 0) {
            System.out.println("OK_CLASS com/tacz/guns/api/TimelessAPI.class");
            System.exit(RC_OK);
        }
        if (checkOnly) {
            System.out.println("PENDING_CLASS com/tacz/guns/api/TimelessAPI.class");
            System.exit(RC_NEEDS_PATCH);
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        // Verify idempotent post-check
        ClassNode verify = new ClassNode(Opcodes.ASM9);
        new ClassReader(outBytes).accept(verify, 0);
        for (TargetMethod tm : TARGETS) {
            MethodNode mn = findMethod(verify, tm.name(), tm.desc());
            if (mn == null || !hasDistGuard(mn)) {
                System.err.println("PRECOND_FAIL: post-verify failed for " + tm.name());
                System.exit(RC_PRECOND_FAIL);
            }
        }
        Files.createDirectories(outFile.getParent());
        Files.write(outFile, outBytes);
        System.out.println("PATCHED_CLASS com/tacz/guns/api/TimelessAPI.class (" + pending + " methods)");
        System.exit(RC_OK);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static AbstractInsnNode firstRealInsn(InsnList il) {
        for (AbstractInsnNode n = il.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) return n;
        }
        return null;
    }

    static boolean hasDistGuard(MethodNode mn) {
        AbstractInsnNode first = firstRealInsn(mn.instructions);
        if (first instanceof MethodInsnNode m1 && m1.getOpcode() == Opcodes.INVOKESTATIC
            && FML_ENV.equals(m1.owner) && "getDist".equals(m1.name)
            && "()Lnet/neoforged/api/distmarker/Dist;".equals(m1.desc)) {
            AbstractInsnNode n2 = m1.getNext();
            if (n2 instanceof MethodInsnNode m2 && m2.getOpcode() == Opcodes.INVOKEVIRTUAL
                && DIST.equals(m2.owner) && "isClient".equals(m2.name) && "()Z".equals(m2.desc)) {
                return true;
            }
        }
        return false;
    }

    static void prependDistGuard(MethodNode mn, String kind) {
        LabelNode lClient = new LabelNode();
        InsnList prefix = new InsnList();
        prefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FML_ENV, "getDist",
            "()Lnet/neoforged/api/distmarker/Dist;", false));
        prefix.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIST, "isClient", "()Z", false));
        prefix.add(new JumpInsnNode(Opcodes.IFNE, lClient));
        switch (kind) {
            case "OPTIONAL" -> {
                prefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty",
                    "()Ljava/util/Optional;", false));
                prefix.add(new InsnNode(Opcodes.ARETURN));
            }
            case "SET" -> {
                prefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Set", "of",
                    "()Ljava/util/Set;", true));
                prefix.add(new InsnNode(Opcodes.ARETURN));
            }
            case "VOID" -> {
                prefix.add(new InsnNode(Opcodes.RETURN));
            }
            default -> throw new IllegalStateException("Unknown kind: " + kind);
        }
        prefix.add(lClient);
        prefix.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insertBefore(mn.instructions.getFirst(), prefix);
    }
}
'''


def find_jdk_bin() -> pathlib.Path:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        p = pathlib.Path(java_home) / "bin"
        if (p / "javac.exe").exists() or (p / "javac").exists():
            return p
    for root in [
        pathlib.Path(r"C:\Program Files\Eclipse Adoptium"),
        pathlib.Path(r"C:\Program Files\Java"),
    ]:
        if root.is_dir():
            for d in sorted(root.iterdir(), reverse=True):
                b = d / "bin"
                if (b / "javac.exe").exists():
                    return b
    javac = shutil.which("javac")
    if javac:
        return pathlib.Path(javac).parent
    raise RuntimeError("No JDK found (set JAVA_HOME)")


def find_asm_cp(asm_dir: str | None) -> str:
    dirs: list[pathlib.Path] = []
    if asm_dir:
        dirs.append(pathlib.Path(asm_dir))
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        dirs.append(pathlib.Path(local_app) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    dirs.append(pathlib.Path.home() / ".gradle" / "caches")
    for d in dirs:
        if not d.is_dir():
            continue
        jars = sorted(
            {
                str(p)
                for p in d.rglob("asm*-9.*.jar")
                if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
            }
        )
        if any("asm-tree-9." in j for j in jars) and any(
            os.path.basename(j).startswith("asm-9.") for j in jars
        ):
            return os.pathsep.join(jars)
    raise RuntimeError(f"No OW2 ASM 9.x jars found; pass --asm-dir (searched {dirs[:2]})")


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            entries = sorted(zin.infolist(), key=lambda i: i.filename)
            with zipfile.ZipFile(tmp_path, "w") as zout:
                for info in entries:
                    if info.is_dir():
                        continue
                    data = replacements.get(info.filename, zin.read(info.filename))
                    zi = zipfile.ZipInfo(info.filename, date_time=ZIP_DT)
                    zi.compress_type = info.compress_type
                    zi.external_attr = 0o644 << 16
                    zout.writestr(zi, data)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="TaCZ Dedicated Server TimelessAPI dist-guard patcher")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("paths", nargs="+")
    args = ap.parse_args()

    jdk = find_jdk_bin()
    javac = str(jdk / ("javac.exe" if os.name == "nt" else "javac"))
    java = str(jdk / ("java.exe" if os.name == "nt" else "java"))
    asm_cp = find_asm_cp(args.asm_dir)

    overall_pending = 0
    with tempfile.TemporaryDirectory(prefix="tacz_dist_") as td:
        td_path = pathlib.Path(td)
        src = td_path / "TaczDistPatcher.java"
        src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
        build_dir = td_path / "build"
        build_dir.mkdir()
        subprocess.run([javac, "-cp", asm_cp, "-d", str(build_dir), str(src)], check=True)
        run_cp = f"{build_dir}{os.pathsep}{asm_cp}"

        for raw_p in args.paths:
            jar_path = pathlib.Path(raw_p)
            if not jar_path.is_file():
                print(f"ERROR: missing JAR {jar_path}", file=sys.stderr)
                return 2
            with zipfile.ZipFile(jar_path, "r") as zf:
                if TARGET_CLASS not in zf.namelist():
                    print(f"PRECOND_FAIL: {TARGET_CLASS} missing in {jar_path}", file=sys.stderr)
                    return 2
                raw_cls = zf.read(TARGET_CLASS)

            in_cls = td_path / f"in_{jar_path.stem}" / TARGET_CLASS
            out_cls = td_path / f"out_{jar_path.stem}" / TARGET_CLASS
            in_cls.parent.mkdir(parents=True, exist_ok=True)
            in_cls.write_bytes(raw_cls)

            sub_mode = "check" if args.check else "apply"
            res = subprocess.run(
                [java, "-cp", run_cp, "TaczDistPatcher", sub_mode, str(in_cls), str(out_cls)],
                capture_output=True,
                text=True,
            )
            if res.stdout:
                print(res.stdout.rstrip())
            if res.stderr:
                print(res.stderr.rstrip(), file=sys.stderr)
            if res.returncode == 2:
                return 2
            if res.returncode not in (0, 1):
                return res.returncode

            if args.check:
                if res.returncode == 1:
                    overall_pending += 1
            else:
                if out_cls.exists():
                    rewrite_jar_deterministic(jar_path, {TARGET_CLASS: out_cls.read_bytes()})
                    print(f"APPLIED {jar_path.name}: 1 class updated | sha256={sha256_file(jar_path)}")
                else:
                    print(f"NOOP {jar_path.name}: already patched | sha256={sha256_file(jar_path)}")

    if args.check and overall_pending > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
