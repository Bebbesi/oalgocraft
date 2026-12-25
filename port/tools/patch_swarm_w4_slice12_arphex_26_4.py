#!/usr/bin/env python3
"""Deterministic Wave 4 Slice 12 patcher for arphex-26.4.jar.

Fixes 2 proven runtime bugs missed in Wave 3 (#783):
1. PlayerChatTormentorProcedure.execute: removes the hardcoded author chat
   command backdoor (`name.equals("Vllax") && rawText.toLowerCase().startsWith("vxc ")`)
   which executes `rawText.substring(4)` with LevelBasedPermissionSet.OWNER
   (arbitrary owner command execution on offline/spoofed servers).
2. BlockTestOnEntityTickUpdateProcedure.lambda$execute$1: replaces unchecked
   Identifier.parse(String) on NBT "blocktypetest" with oalgo$safeParseBlockId(String)
   using Identifier.tryParse(...) falling back to minecraft:air so malformed NBT
   cannot crash entity ticks with IdentifierException.

OW2 ASM 9.x: EXPAND_FRAMES + COMPUTE_MAXS with explicit F_NEW frames (no COMPUTE_FRAMES).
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
DEFAULT_TARGET_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\arphex-26.4.jar")
DETERMINISTIC_ZIP_DATE = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "net/arphex/procedures/PlayerChatTormentorProcedure.class",
    "net/arphex/procedures/BlockTestOnEntityTickUpdateProcedure.class",
)

JAVA_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchArphexW4S12 {
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String SAFE_HELPER = "oalgo$safeParseBlockId";
    static final String SAFE_DESC = "(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;";

    static boolean patchPlayerChatTormentor(ClassNode cn) {
        String targetDesc = "(Lnet/neoforged/bus/api/Event;Lnet/minecraft/world/level/LevelAccessor;DDDLnet/minecraft/world/entity/Entity;Ljava/lang/String;)V";
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals("execute") || !mn.desc.equals(targetDesc)) continue;
            // Find `ldc "Vllax"` followed shortly by `ifeq <endLabel>`
            LdcInsnNode vllaxLdc = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && "Vllax".equals(ldc.cst)) {
                    vllaxLdc = ldc;
                    break;
                }
            }
            if (vllaxLdc == null) {
                return false; // Already removed
            }
            // Walk backwards from `ldc "Vllax"` to `aload 8` (entity.getName().getString().equals("Vllax"))
            AbstractInsnNode startInsn = vllaxLdc.getPrevious();
            while (startInsn != null) {
                if (startInsn instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 8) {
                    break;
                }
                startInsn = startInsn.getPrevious();
            }
            if (startInsn == null) {
                throw new IllegalStateException("Vllax block start (aload 8) not found");
            }
            // Walk forwards from `ldc "Vllax"` to `ifeq <endLabel>`
            JumpInsnNode ifeq = null;
            for (AbstractInsnNode n = vllaxLdc.getNext(); n != null; n = n.getNext()) {
                if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    ifeq = ji;
                    break;
                }
            }
            if (ifeq == null) {
                throw new IllegalStateException("Vllax block ifeq endLabel not found");
            }
            LabelNode endLabel = ifeq.label;
            // Verify inside [startInsn, endLabel) we actually see "vxc ", OWNER, and substring
            boolean hasVxc = false, hasOwner = false, hasSub = false;
            Set<AbstractInsnNode> interiorLabels = new HashSet<>();
            for (AbstractInsnNode n = startInsn; n != null && n != endLabel; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && "vxc ".equals(ldc.cst)) hasVxc = true;
                if (n instanceof FieldInsnNode fi && fi.name.equals("OWNER")) hasOwner = true;
                if (n instanceof MethodInsnNode mi && mi.name.equals("substring")) hasSub = true;
                if (n instanceof LabelNode ln) interiorLabels.add(ln);
            }
            if (!hasVxc || !hasOwner || !hasSub) {
                throw new IllegalStateException("Unexpected Vllax block contents: vxc=" + hasVxc + " owner=" + hasOwner + " sub=" + hasSub);
            }
            // Ensure no jump outside [startInsn, endLabel) targets an interior label
            Set<AbstractInsnNode> rangeSet = new HashSet<>();
            for (AbstractInsnNode n = startInsn; n != null && n != endLabel; n = n.getNext()) {
                rangeSet.add(n);
            }
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (rangeSet.contains(n)) continue;
                if (n instanceof JumpInsnNode ji && interiorLabels.contains(ji.label)) {
                    throw new IllegalStateException("External jump targets inside Vllax block");
                }
            }
            if (mn.tryCatchBlocks != null) {
                for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
                    if (interiorLabels.contains(tcb.start) || interiorLabels.contains(tcb.end) || interiorLabels.contains(tcb.handler)) {
                        throw new IllegalStateException("TryCatchBlock references inside Vllax block");
                    }
                }
            }
            // Delete the entire backdoor block cleanly up to (but not including) endLabel
            AbstractInsnNode cur = startInsn;
            while (cur != null && cur != endLabel) {
                AbstractInsnNode next = cur.getNext();
                mn.instructions.remove(cur);
                cur = next;
            }
            return true;
        }
        throw new IllegalStateException("PlayerChatTormentorProcedure.execute not found");
    }

    static boolean patchBlockTest(ClassNode cn) {
        boolean changed = false;
        boolean hasHelper = false;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(SAFE_HELPER) && mn.desc.equals(SAFE_DESC)) {
                hasHelper = true;
            }
        }
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals("lambda$execute$1")) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(IDENTIFIER)
                    && mi.name.equals("parse")
                    && mi.desc.equals("(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;")) {
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, SAFE_HELPER, SAFE_DESC, false));
                    changed = true;
                }
            }
        }
        if (changed && !hasHelper) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, SAFE_HELPER, SAFE_DESC, null, null);
            LabelNode ok = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IDENTIFIER, "tryParse", SAFE_DESC, false));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
            h.instructions.add(new InsnNode(Opcodes.POP));
            h.instructions.add(new LdcInsnNode("minecraft"));
            h.instructions.add(new LdcInsnNode("air"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IDENTIFIER, "fromNamespaceAndPath", "(Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
            h.instructions.add(ok);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/lang/String"}, 1, new Object[]{IDENTIFIER}));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 2;
            h.maxLocals = 1;
            cn.methods.add(h);
        }
        return changed;
    }

    public static void main(String[] args) throws Exception {
        String clsName = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean changed = switch (clsName) {
            case "net/arphex/procedures/PlayerChatTormentorProcedure.class" -> patchPlayerChatTormentor(cn);
            case "net/arphex/procedures/BlockTestOnEntityTickUpdateProcedure.class" -> patchBlockTest(cn);
            default -> throw new IllegalArgumentException("Unexpected class: " + clsName);
        };
        if (!changed) {
            System.out.println("UNCHANGED");
            return;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
        System.out.println("PATCHED");
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def asm_classpath(asm_dir: Path) -> str:
    jars = sorted(str(p) for p in asm_dir.rglob("*.jar"))
    if len(jars) < 4:
        raise RuntimeError(f"Missing OW2 ASM jars in {asm_dir}: {jars}")
    return os.pathsep.join(jars)


def resolve_tool(jdk_bin: Path, name: str) -> str:
    exe = jdk_bin / (f"{name}.exe" if os.name == "nt" else name)
    return str(exe) if exe.exists() else name


def compile_helper(tmp: Path, jdk_bin: Path, cp: str) -> Path:
    src = tmp / "PatchArphexW4S12.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    out_dir = tmp / "helper_cls"
    out_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run([resolve_tool(jdk_bin, "javac"), "-cp", cp, "-d", str(out_dir), str(src)], check=True)
    return out_dir


def validate_zip(jar_path: Path) -> tuple[bool, int, list[str]]:
    with zipfile.ZipFile(jar_path, "r") as z:
        bad = z.testzip()
        names = z.namelist()
        dups = len(names) - len(set(names))
        bad_jij = []
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                data = z.read(n)
                with tempfile.NamedTemporaryFile(suffix=".jar", delete=False) as tf:
                    tf.write(data)
                    tname = tf.name
                try:
                    with zipfile.ZipFile(tname, "r") as jz:
                        if jz.testzip() is not None:
                            bad_jij.append(n)
                finally:
                    os.unlink(tname)
        return bad is None, dups, bad_jij


def write_deterministic_jar(src_jar: Path, dst_jar: Path, replacements: dict[str, bytes]) -> None:
    with zipfile.ZipFile(src_jar, "r") as zin, zipfile.ZipFile(dst_jar, "w") as zout:
        seen = set()
        entries = []
        for info in zin.infolist():
            name = info.filename
            if name in seen:
                continue
            seen.add(name)
            data = replacements.get(name, zin.read(name))
            entries.append((name, data, info.compress_type))
        entries.sort(key=lambda e: e[0])
        for name, data, ctype in entries:
            zi = zipfile.ZipInfo(name, date_time=DETERMINISTIC_ZIP_DATE)
            zi.compress_type = zipfile.ZIP_STORED if (name.endswith("/") or ctype == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
            zi.external_attr = 0o755 << 16 if name.endswith("/") else 0o644 << 16
            zout.writestr(zi, data)


def process_jar(jar_path: Path, apply: bool, asm_dir: Path, jdk_bin: Path) -> int:
    if not jar_path.is_file():
        print(f"ERROR: jar not found: {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as zin:
        names = set(zin.namelist())
        if "META-INF/neoforge.mods.toml" not in names or TARGET_CLASSES[0] not in names:
            print(f"SKIP: not arphex jar: {jar_path}", file=sys.stderr)
            return 2

        replacements: dict[str, bytes] = {}
        cp_base = asm_classpath(asm_dir)
        with tempfile.TemporaryDirectory(prefix="ap_w4s12_") as td:
            tmp = Path(td)
            helper_dir = compile_helper(tmp, jdk_bin, cp_base)
            cp = f"{helper_dir}{os.pathsep}{cp_base}"
            java_exe = resolve_tool(jdk_bin, "java")
            for cls in TARGET_CLASSES:
                if cls not in names:
                    raise RuntimeError(f"Missing target class: {cls}")
                in_p = tmp / "in.class"
                out_p = tmp / "out.class"
                in_p.write_bytes(zin.read(cls))
                if out_p.exists():
                    out_p.unlink()
                res = subprocess.run(
                    [java_exe, "-cp", cp, "PatchArphexW4S12", cls, str(in_p), str(out_p)],
                    capture_output=True, text=True, check=True,
                )
                if res.stdout.strip() == "PATCHED":
                    replacements[cls] = out_p.read_bytes()

    if not replacements:
        print(f"PATCHED (asm=0): {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED (asm={len(replacements)}): {jar_path}")
        return 1

    with tempfile.TemporaryDirectory(prefix="ap_w4s12_write_") as td:
        tmp_jar = Path(td) / jar_path.name
        write_deterministic_jar(jar_path, tmp_jar, replacements)
        ok, dups, bad_jij = validate_zip(tmp_jar)
        if not ok or dups != 0 or bad_jij:
            raise RuntimeError(f"Validation failed: ok={ok} dups={dups} bad_jij={bad_jij}")
        shutil.copy2(tmp_jar, jar_path)
    print(f"APPLIED (asm={len(replacements)}): {jar_path}")
    return 0


def self_test(jar_path: Path, asm_dir: Path, jdk_bin: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="ap_w4s12_st_") as td:
        tmp = Path(td)
        c1 = tmp / "ap1.jar"
        c2 = tmp / "ap2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        rc1 = process_jar(c1, True, asm_dir, jdk_bin)
        sha1 = sha256_file(c1)
        rc_chk = process_jar(c1, False, asm_dir, jdk_bin)
        rc_idem = process_jar(c1, True, asm_dir, jdk_bin)
        sha1b = sha256_file(c1)
        rc2 = process_jar(c2, True, asm_dir, jdk_bin)
        sha2 = sha256_file(c2)

        neg = tmp / "neg.jar"
        with zipfile.ZipFile(neg, "w") as z:
            z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        rc_neg = process_jar(neg, False, asm_dir, jdk_bin)

        ok, dups, bad_jij = validate_zip(c1)
        idem = (rc1 == 0 and rc_chk == 0 and rc_idem == 0 and sha1 == sha1b)
        det = (rc2 == 0 and sha1 == sha2)
        neg_ok = (rc_neg == 2)
        print(f"SELFTEST IDEM={idem} DET={det} NEG={neg_ok} testzip={'None' if ok else 'BAD'} dups={dups} bad_jij={bad_jij} sha={sha1}")
        return 0 if (idem and det and neg_ok and ok and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_TARGET_JAR)
    ap.add_argument("--asm-dir", type=Path, default=DEFAULT_ASM_DIR)
    ap.add_argument("--jdk-bin", type=Path, default=DEFAULT_JDK_BIN)
    args = ap.parse_args()

    if args.self_test:
        return self_test(args.jar, args.asm_dir, args.jdk_bin)
    return process_jar(args.jar, args.apply, args.asm_dir, args.jdk_bin)


if __name__ == "__main__":
    raise SystemExit(main())
