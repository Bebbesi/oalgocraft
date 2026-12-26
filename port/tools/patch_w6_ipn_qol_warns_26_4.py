#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Wave-6 IPN warning & PingWheel memory leak.

Fixes (MC 26.4 / NeoForge 26.4):
1. `InventoryProfilesNext-neoforge-26.4-2.3.9.jar`
   (`org/anti_ad/mc/ipnext/neoforge/IPNMixinPlugin.class`):
   - `resolveMyDependencies()V` unconditionally logs an obsolete Forge-9088 WARN:
     `Inventory Profiles Next: Doing our own dependency resolving! Because Forge is being Forge....:
     https://github.com/MinecraftForge/MinecraftForge/issues/9088`
     NeoForge 26.4 validates `META-INF/neoforge.mods.toml` `[[dependencies]]` natively
     (`libipn` mandatory `[6.10.0, 6.11)`), and the plugin's own missing-dependency failure
     messages already log at INFO.
   - Demotes ONLY that `Logger.warn(String)` call to `Logger.info(String)`. Keeps 100% of
     the defensive dependency-resolution guard (`shouldLoad`, `resolved`, `getModFileById`,
     `DependencyType.REQUIRED`, failure path) intact with zero StackMapTable changes.

2. `VisualsQoL-Shared-Suite-26.4.jar`
   (`nx/pingwheel/common/core/GameContext.class`):
   - `updateDimension()V` (called every client tick by `CommonClient.onTick()`) returns
     early when `CommonClient.Game.level == null`, leaving `private static ClientLevel lastWorld`
     strongly referencing the entire disconnected `ClientLevel` (chunks, entities, block entities)
     while on the title screen until the player joins a new world.
   - Reads `CommonClient.Game.level` once into a local; when `null`, clears `lastWorld = null`
     and resets `dimension = 0` before returning. Preserves identical in-world behavior.

Uses OW2 ASM 9.x (`EXPAND_FRAMES`, `COMPUTE_MAXS`, explicit `F_NEW` frames),
`CheckClassAdapter.verify`, and `Analyzer<BasicVerifier>`. Deterministic and idempotent,
preserving entry order, dates, attributes, and `ZIP_STORED` on directories and nested JARs.

Usage:
  py port/tools/patch_w6_ipn_qol_warns_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
  py port/tools/patch_w6_ipn_qol_warns_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from jar_tools import (  # noqa: E402
    find_asm_jars,
    find_java_tools,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

IPN_JAR = "InventoryProfilesNext-neoforge-26.4-2.3.9.jar"
IPN_CLS = "org/anti_ad/mc/ipnext/neoforge/IPNMixinPlugin.class"

VISUALS_JAR = "VisualsQoL-Shared-Suite-26.4.jar"
PINGWHEEL_CLS = "nx/pingwheel/common/core/GameContext.class"

JAVA_PATCHER_SOURCE = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchW6IpnQolWarns {
    private static final String IPN_LOG_MSG =
        "Inventory Profiles Next: Doing our own dependency resolving! "
        + "Because Forge is being Forge....: https://github.com/MinecraftForge/MinecraftForge/issues/9088";
    private static final String LOG4J_LOGGER = "org/apache/logging/log4j/Logger";
    private static final String LOG_STR_DESC = "(Ljava/lang/String;)V";

    private static final String PW_COMMON = "nx/pingwheel/common/CommonClient";
    private static final String PW_CTX = "nx/pingwheel/common/core/GameContext";
    private static final String MC_CLS = "net/minecraft/client/Minecraft";
    private static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    private static final String CLIENT_LEVEL_DESC = "Lnet/minecraft/client/multiplayer/ClientLevel;";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            throw new IllegalArgumentException(
                "Usage: PatchW6IpnQolWarns <ipn|pingwheel> <check|apply> <classFile>");
        }
        String target = args[0];
        String mode = args[1];
        Path clsPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(clsPath);

        if ("ipn".equals(target)) {
            handleIpn(mode, clsPath, raw);
        } else if ("pingwheel".equals(target)) {
            handlePingWheel(mode, clsPath, raw);
        } else {
            throw new IllegalArgumentException("Unknown target: " + target);
        }
    }

    private static void handleIpn(String mode, Path clsPath, byte[] raw) throws Exception {
        boolean patched = isIpnPatched(raw);
        if ("check".equals(mode)) {
            System.out.println("CHECK ipn_dep_warn_demoted=" + patched);
            System.exit(patched ? 0 : 1);
            return;
        }
        if (!"apply".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }
        if (patched) {
            verifyClass("IPNMixinPlugin", raw);
            System.out.println("APPLIED ipn changed=false verified=1/1");
            return;
        }
        byte[] out = patchIpn(raw);
        verifyClass("IPNMixinPlugin", out);
        Files.write(clsPath, out);
        System.out.println("APPLIED ipn changed=true verified=1/1");
    }

    private static boolean isIpnPatched(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "resolveMyDependencies", "()V");
        if (mn == null) {
            throw new IllegalStateException("IPNMixinPlugin.resolveMyDependencies()V not found");
        }
        int warnHits = 0;
        int infoHits = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LdcInsnNode ldc && IPN_LOG_MSG.equals(ldc.cst)) {
                AbstractInsnNode next = nextReal(insn);
                if (next instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && LOG4J_LOGGER.equals(mi.owner)
                        && LOG_STR_DESC.equals(mi.desc)) {
                    if ("warn".equals(mi.name)) {
                        warnHits++;
                    } else if ("info".equals(mi.name)) {
                        infoHits++;
                    } else {
                        throw new IllegalStateException("Unexpected logger method: " + mi.name);
                    }
                } else {
                    throw new IllegalStateException("Expected Logger call immediately after IPN LDC");
                }
            }
        }
        if (warnHits + infoHits != 1) {
            throw new IllegalStateException(
                "Expected exactly 1 IPN Forge-9088 log call, found warn=" + warnHits + " info=" + infoHits);
        }
        return warnHits == 0 && infoHits == 1;
    }

    private static byte[] patchIpn(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "resolveMyDependencies", "()V");
        if (mn == null) {
            throw new IllegalStateException("IPNMixinPlugin.resolveMyDependencies()V not found");
        }
        int replaced = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LdcInsnNode ldc && IPN_LOG_MSG.equals(ldc.cst)) {
                AbstractInsnNode next = nextReal(insn);
                if (next instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && LOG4J_LOGGER.equals(mi.owner)
                        && "warn".equals(mi.name)
                        && LOG_STR_DESC.equals(mi.desc)) {
                    mi.name = "info";
                    replaced++;
                }
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 IPN warn->info rewrite, applied " + replaced);
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static void handlePingWheel(String mode, Path clsPath, byte[] raw) throws Exception {
        boolean patched = isPingWheelPatched(raw);
        if ("check".equals(mode)) {
            System.out.println("CHECK pingwheel_lastworld_cleared=" + patched);
            System.exit(patched ? 0 : 1);
            return;
        }
        if (!"apply".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }
        if (patched) {
            verifyClass("GameContext", raw);
            System.out.println("APPLIED pingwheel changed=false verified=1/1");
            return;
        }
        byte[] out = patchPingWheel(raw);
        verifyClass("GameContext", out);
        Files.write(clsPath, out);
        System.out.println("APPLIED pingwheel changed=true verified=1/1");
    }

    private static boolean isPingWheelPatched(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "updateDimension", "()V");
        if (mn == null) {
            throw new IllegalStateException("GameContext.updateDimension()V not found");
        }
        boolean clearsLastWorld = false;
        boolean resetsDimension = false;
        AbstractInsnNode prev = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == -1) {
                continue;
            }
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.PUTSTATIC
                    && PW_CTX.equals(fi.owner)) {
                if ("lastWorld".equals(fi.name) && CLIENT_LEVEL_DESC.equals(fi.desc)
                        && prev != null && prev.getOpcode() == Opcodes.ACONST_NULL) {
                    clearsLastWorld = true;
                } else if ("dimension".equals(fi.name) && "I".equals(fi.desc)
                        && prev != null && prev.getOpcode() == Opcodes.ICONST_0) {
                    resetsDimension = true;
                }
            }
            prev = insn;
        }
        return clearsLastWorld && resetsDimension;
    }

    private static byte[] patchPingWheel(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "updateDimension", "()V");
        if (mn == null) {
            throw new IllegalStateException("GameContext.updateDimension()V not found");
        }
        boolean sawGame = false;
        boolean sawLastWorld = false;
        boolean sawHashCode = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi) {
                if (PW_COMMON.equals(fi.owner) && "Game".equals(fi.name)) {
                    sawGame = true;
                }
                if (PW_CTX.equals(fi.owner) && "lastWorld".equals(fi.name) && CLIENT_LEVEL_DESC.equals(fi.desc)) {
                    sawLastWorld = true;
                }
            } else if (insn instanceof MethodInsnNode mi
                    && "net/minecraft/resources/Identifier".equals(mi.owner)
                    && "hashCode".equals(mi.name)
                    && "()I".equals(mi.desc)) {
                sawHashCode = true;
            }
        }
        if (!sawGame || !sawLastWorld || !sawHashCode) {
            throw new IllegalStateException(
                "Unexpected GameContext.updateDimension()V structure: game=" + sawGame
                + " lastWorld=" + sawLastWorld + " hashCode=" + sawHashCode);
        }

        InsnList insns = new InsnList();
        LabelNode lblNonNull = new LabelNode();
        LabelNode lblUpdate = new LabelNode();

        // ClientLevel level = CommonClient.Game.level;
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, PW_COMMON, "Game", "L" + MC_CLS + ";"));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, MC_CLS, "level", CLIENT_LEVEL_DESC));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 0));
        // if (level == null) { lastWorld = null; dimension = 0; return; }
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new JumpInsnNode(Opcodes.IFNONNULL, lblNonNull));
        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new FieldInsnNode(Opcodes.PUTSTATIC, PW_CTX, "lastWorld", CLIENT_LEVEL_DESC));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new FieldInsnNode(Opcodes.PUTSTATIC, PW_CTX, "dimension", "I"));
        insns.add(new InsnNode(Opcodes.RETURN));
        // if (lastWorld == level) return;
        insns.add(lblNonNull);
        insns.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { CLIENT_LEVEL }, 0, new Object[0]));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, PW_CTX, "lastWorld", CLIENT_LEVEL_DESC));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lblUpdate));
        insns.add(new InsnNode(Opcodes.RETURN));
        // lastWorld = level; dimension = level.dimension().identifier().hashCode();
        insns.add(lblUpdate);
        insns.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { CLIENT_LEVEL }, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.PUTSTATIC, PW_CTX, "lastWorld", CLIENT_LEVEL_DESC));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, CLIENT_LEVEL, "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey", "identifier",
            "()Lnet/minecraft/resources/Identifier;", false));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "hashCode", "()I", false));
        insns.add(new FieldInsnNode(Opcodes.PUTSTATIC, PW_CTX, "dimension", "I"));
        insns.add(new InsnNode(Opcodes.RETURN));

        mn.instructions = insns;
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) {
            mn.localVariables.clear();
        }
        mn.maxLocals = 1;
        mn.maxStack = 2;

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn.getNext();
        while (cur != null && cur.getOpcode() == -1) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static void verifyClass(String label, byte[] bytecode) {
        ClassReader cr = new ClassReader(bytecode);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException(
                    "BasicVerifier failed for " + label + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }
}
"""


def compile_java_tool(td: Path, asm_dir: Path | None) -> tuple[str, str, Path]:
    javac, java = find_java_tools()
    asm_jars = find_asm_jars(asm_dir)
    asm_cp = os.pathsep.join(str(p) for p in asm_jars)
    src_path = td / "PatchW6IpnQolWarns.java"
    out_dir = td / "classes"
    out_dir.mkdir(parents=True, exist_ok=True)
    src_path.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
    argfile = td / "javac.args"
    argfile.write_text(
        '-cp "' + asm_cp.replace("\\", "\\\\") + '"\n',
        encoding="utf-8",
        newline="\n",
    )
    proc = subprocess.run(
        [javac, "--release", "21", f"@{argfile}", "-d", str(out_dir), str(src_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    run_cp = str(out_dir) + os.pathsep + asm_cp
    return java, run_cp, out_dir


def run_class_patch(
    java: str,
    run_cp: str,
    td: Path,
    jar_path: Path,
    target: str,
    entry_name: str,
    mode: str,
) -> tuple[int, bytes | None, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if entry_name not in zf.namelist():
            raise RuntimeError(f"Missing {entry_name} in {jar_path.name}")
        raw = zf.read(entry_name)
    cls_file = td / f"{target}.class"
    cls_file.write_bytes(raw)
    argfile = td / f"java_{target}_{mode}.args"
    argfile.write_text(
        '-cp "' + run_cp.replace("\\", "\\\\") + '"\n',
        encoding="utf-8",
        newline="\n",
    )
    proc = subprocess.run(
        [java, f"@{argfile}", "PatchW6IpnQolWarns", target, mode, str(cls_file)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    msg = (proc.stdout + proc.stderr).strip()
    if mode == "check":
        return proc.returncode, None, msg
    if proc.returncode != 0:
        raise RuntimeError(f"PatchW6IpnQolWarns failed ({target}/{mode}):\n{msg}")
    new_bytes = cls_file.read_bytes()
    return 0, (new_bytes if new_bytes != raw else None), msg


def collect_targets(paths: list[str]) -> list[tuple[str, str, Path]]:
    spec = {
        IPN_JAR: ("ipn", IPN_CLS),
        VISUALS_JAR: ("pingwheel", PINGWHEEL_CLS),
    }
    found: list[tuple[str, str, Path]] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name, (target, entry) in spec.items():
                cand = p / name
                if cand.is_file():
                    resolved = cand.resolve()
                    if resolved not in seen:
                        seen.add(resolved)
                        found.append((target, entry, cand))
        elif p.is_file() and p.name in spec:
            resolved = p.resolve()
            if resolved not in seen:
                seen.add(resolved)
                target, entry = spec[p.name]
                found.append((target, entry, p))
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wave-6 OW2 ASM 9.x patcher for InventoryProfilesNext and VisualsQoL-Shared-Suite"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if unpatched")
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently")
    parser.add_argument("--asm-dir", type=Path, default=None, help="Directory with OW2 ASM 9.x jars")
    parser.add_argument("paths", nargs="+", help="Mods directory or target JAR path(s)")
    args = parser.parse_args(argv)

    targets = collect_targets(args.paths)
    if not targets:
        print(f"[w6-ipn-qol-warns] ERROR: no target JARs found in {args.paths}", file=sys.stderr)
        return 2

    pending = 0
    with tempfile.TemporaryDirectory(prefix="oalgo_w6_ipn_qol_") as tmp:
        td = Path(tmp)
        java, run_cp, _ = compile_java_tool(td, args.asm_dir)
        for target, entry, jar in targets:
            if args.check:
                rc, _, msg = run_class_patch(java, run_cp, td, jar, target, entry, "check")
                print(f"[w6-ipn-qol-warns] {'OK' if rc == 0 else 'PENDING'} {jar.name}: {msg}")
                if rc != 0:
                    pending += 1
            else:
                _, new_bytes, msg = run_class_patch(java, run_cp, td, jar, target, entry, "apply")
                if new_bytes is not None:
                    rewrite_jar_atomic(jar, {entry: new_bytes})
                    verify_zip_integrity(jar)
                rc, _, chk_msg = run_class_patch(java, run_cp, td, jar, target, entry, "check")
                if rc != 0:
                    print(
                        f"[w6-ipn-qol-warns] ERROR: post-apply check failed for {jar.name}: {chk_msg}",
                        file=sys.stderr,
                    )
                    return 2
                status = "APPLIED" if new_bytes is not None else "UP-TO-DATE"
                print(
                    f"[w6-ipn-qol-warns] {status} {jar.name}: {msg}; {chk_msg}; "
                    f"sha256={sha256_file(jar)}"
                )

    return 1 if (args.check and pending > 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
