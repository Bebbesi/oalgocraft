#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Wave 1 #1966 Creative tab
sidebar coordination (MC 26.4):

1. LetsDo-Suite-26.4.jar (--target letsdo):
   - net/satisfy/foundation/client/creative/CreativeSideTabs.class:
     * Rewrites `get(CreativeModeTab)` to return `List.of()` so Let's Do
       Foundation's own left sidebar (`foundation$renderSideTabs` /
       `foundation$clickSideTab` / `foundation$applySideTab`) never collides
       with or overwrites OalgoCraft's unified Let's Do left sub-tab sidebar.
     * Preserves all prior LetsDo-Suite patches (including PR #311 `farm_and_charm`
       `GeneralUtil$GrowthSpeedUtil.init`).

2. tacz-neoforge-26.4-1.2.0-hotfix2.jar (--target tacz):
   - com/tacz/guns/config/client/RenderConfig.class:
     * Changes the default of `RenderCreativePackSidebar` from `true` (`iconst_1`)
       to `false` (`iconst_0`) so even if a player has no `config/tacz-client.toml`,
       TaCZ's left pack sidebar stays disabled and never overlaps OalgoCraft's
       unified TaCZ left sub-tab bar (while still letting a player opt back in via
       config if desired).

Uses OW2 ASM 9.x with ClassWriter.COMPUTE_MAXS only, strict precondition guards
(exit code 2 on mismatch), and deterministic ZIP timestamps (1980-01-01 00:00:00).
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

TARGET_MAP = {
    "letsdo": "net/satisfy/foundation/client/creative/CreativeSideTabs.class",
    "tacz": "com/tacz/guns/config/client/RenderConfig.class",
}

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;

public final class V21CreativeSidebarsPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    public static void main(String[] args) throws Exception {
        if (args.length != 4) {
            System.err.println("usage: V21CreativeSidebarsPatcher <letsdo|tacz> <check|patch> <inClass> <outClass>");
            System.exit(RC_PRECOND_FAIL);
        }
        String target = args[0];
        boolean checkOnly = "check".equals(args[1]);
        Path inPath = Path.of(args[2]);
        Path outPath = Path.of(args[3]);
        if (!Files.isRegularFile(inPath)) {
            System.err.println("PRECOND_FAIL: missing class " + inPath);
            System.exit(RC_PRECOND_FAIL);
        }
        byte[] raw = Files.readAllBytes(inPath);
        int rc = "letsdo".equals(target)
                ? handleLetsDo(raw, checkOnly, outPath)
                : ("tacz".equals(target) ? handleTacz(raw, checkOnly, outPath) : RC_PRECOND_FAIL);
        System.exit(rc);
    }

    static int handleLetsDo(byte[] raw, boolean checkOnly, Path outPath) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!"net/satisfy/foundation/client/creative/CreativeSideTabs".equals(cn.name)) {
            System.err.println("PRECOND_FAIL: unexpected class " + cn.name);
            return RC_PRECOND_FAIL;
        }
        MethodNode getMethod = findMethod(cn, "get", "(Lnet/minecraft/world/item/CreativeModeTab;)Ljava/util/List;");
        if (getMethod == null) {
            System.err.println("PRECOND_FAIL: missing CreativeSideTabs.get(CreativeModeTab)");
            return RC_PRECOND_FAIL;
        }

        // Check if already patched: body is simply `invokestatic List.of()List; areturn`
        AbstractInsnNode first = firstReal(getMethod.instructions);
        AbstractInsnNode second = first != null ? nextReal(first) : null;
        boolean alreadyPatched = first instanceof MethodInsnNode
                && first.getOpcode() == Opcodes.INVOKESTATIC
                && "java/util/List".equals(((MethodInsnNode) first).owner)
                && "of".equals(((MethodInsnNode) first).name)
                && "()Ljava/util/List;".equals(((MethodInsnNode) first).desc)
                && second != null
                && second.getOpcode() == Opcodes.ARETURN
                && nextReal(second) == null;

        if (alreadyPatched) {
            System.out.println("CHECK_OK: CreativeSideTabs.get already returns List.of()");
            if (!checkOnly) {
                Files.write(outPath, raw);
            }
            return RC_OK;
        }

        // Verify original references BuiltInRegistries.CREATIVE_MODE_TAB
        boolean hasRegistry = false;
        for (AbstractInsnNode insn : getMethod.instructions) {
            if (insn instanceof FieldInsnNode
                    && "CREATIVE_MODE_TAB".equals(((FieldInsnNode) insn).name)) {
                hasRegistry = true;
                break;
            }
        }
        if (!hasRegistry) {
            System.err.println("PRECOND_FAIL: unexpected CreativeSideTabs.get body");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) {
            System.out.println("CHECK_NEEDS_PATCH: CreativeSideTabs.get still active");
            return RC_NEEDS_PATCH;
        }

        getMethod.instructions.clear();
        getMethod.tryCatchBlocks.clear();
        if (getMethod.localVariables != null) {
            getMethod.localVariables.clear();
        }
        getMethod.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        getMethod.instructions.add(new InsnNode(Opcodes.ARETURN));
        getMethod.maxStack = 1;
        getMethod.maxLocals = 1;

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
        System.out.println("PATCHED: CreativeSideTabs.get -> List.of()");
        return RC_OK;
    }

    static int handleTacz(byte[] raw, boolean checkOnly, Path outPath) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!"com/tacz/guns/config/client/RenderConfig".equals(cn.name)) {
            System.err.println("PRECOND_FAIL: unexpected class " + cn.name);
            return RC_PRECOND_FAIL;
        }
        MethodNode initMethod = findMethod(cn, "init", "(Lnet/neoforged/neoforge/common/ModConfigSpec$Builder;)V");
        if (initMethod == null) {
            System.err.println("PRECOND_FAIL: missing RenderConfig.init(Builder)");
            return RC_PRECOND_FAIL;
        }

        AbstractInsnNode targetConst = null;
        for (AbstractInsnNode insn : initMethod.instructions) {
            if (insn instanceof LdcInsnNode && "RenderCreativePackSidebar".equals(((LdcInsnNode) insn).cst)) {
                AbstractInsnNode n1 = nextReal(insn);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                if (n1 != null && (n1.getOpcode() == Opcodes.ICONST_0 || n1.getOpcode() == Opcodes.ICONST_1)
                        && n2 instanceof MethodInsnNode
                        && "define".equals(((MethodInsnNode) n2).name)) {
                    targetConst = n1;
                    break;
                }
            }
        }
        if (targetConst == null) {
            System.err.println("PRECOND_FAIL: RenderCreativePackSidebar define pattern not found");
            return RC_PRECOND_FAIL;
        }

        if (targetConst.getOpcode() == Opcodes.ICONST_0) {
            System.out.println("CHECK_OK: TaCZ RenderCreativePackSidebar already defaults false");
            if (!checkOnly) {
                Files.write(outPath, raw);
            }
            return RC_OK;
        }
        if (checkOnly) {
            System.out.println("CHECK_NEEDS_PATCH: TaCZ RenderCreativePackSidebar defaults true");
            return RC_NEEDS_PATCH;
        }

        initMethod.instructions.set(targetConst, new InsnNode(Opcodes.ICONST_0));
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
        System.out.println("PATCHED: TaCZ RenderCreativePackSidebar default=false");
        return RC_OK;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        return null;
    }

    static AbstractInsnNode firstReal(InsnList list) {
        AbstractInsnNode n = list.getFirst();
        while (n != null && (n.getType() == AbstractInsnNode.LABEL
                || n.getType() == AbstractInsnNode.LINE
                || n.getType() == AbstractInsnNode.FRAME)) {
            n = n.getNext();
        }
        return n;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode n = insn.getNext();
        while (n != null && (n.getType() == AbstractInsnNode.LABEL
                || n.getType() == AbstractInsnNode.LINE
                || n.getType() == AbstractInsnNode.FRAME)) {
            n = n.getNext();
        }
        return n;
    }
}
'''


def find_java_tool(name: str) -> str:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = pathlib.Path(java_home) / "bin" / (name + (".exe" if os.name == "nt" else ""))
        if cand.is_file():
            return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise RuntimeError(f"Could not locate {name}; set JAVA_HOME to JDK 25.")


def find_asm_jars(explicit_dir: str | None) -> list[pathlib.Path]:
    needed = ("asm-", "asm-tree-", "asm-commons-", "asm-util-")
    search_roots: list[pathlib.Path] = []
    if explicit_dir:
        search_roots.append(pathlib.Path(explicit_dir))
    env_asm = os.environ.get("OALGO_ASM_DIR")
    if env_asm:
        search_roots.append(pathlib.Path(env_asm))
    gradle_cache = pathlib.Path.home() / ".gradle" / "caches"
    if gradle_cache.is_dir():
        search_roots.append(gradle_cache)
    m2 = pathlib.Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm"
    if m2.is_dir():
        search_roots.append(m2)

    found: dict[str, pathlib.Path] = {}
    for root in search_roots:
        if not root.exists():
            continue
        for p in root.rglob("asm*.jar"):
            name = p.name
            if not name.endswith(".jar") or "-sources" in name or "-javadoc" in name:
                continue
            for pref in needed:
                if pref == "asm-":
                    if not (name.startswith("asm-") and len(name) > 4 and name[4].isdigit()):
                        continue
                elif not name.startswith(pref):
                    continue
                if "9." in name:
                    cur = found.get(pref)
                    if cur is None or name > cur.name:
                        found[pref] = p
        if "asm-" in found and "asm-tree-" in found:
            break

    if "asm-" not in found or "asm-tree-" not in found:
        raise RuntimeError("Could not find OW2 ASM 9.x jars (pass --asm-dir or set OALGO_ASM_DIR).")
    return [found[k] for k in needed if k in found]


def detect_target(jar_path: pathlib.Path, explicit: str | None) -> str | None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    if explicit:
        return explicit if TARGET_MAP[explicit] in names else None
    matches = [k for k, entry in TARGET_MAP.items() if entry in names]
    return matches[0] if len(matches) == 1 else None


def write_deterministic_jar(src_jar: pathlib.Path, dst_jar: pathlib.Path, replacements: dict[str, bytes]) -> str:
    tmp_dst = dst_jar.with_suffix(dst_jar.suffix + ".tmp")
    with zipfile.ZipFile(src_jar, "r") as zin:
        entries = sorted(zin.infolist(), key=lambda i: i.filename)
        with zipfile.ZipFile(tmp_dst, "w") as zout:
            seen: set[str] = set()
            for info in entries:
                name = info.filename
                if name in seen:
                    continue
                seen.add(name)
                if name.startswith("META-INF/") and name.upper().endswith((".SF", ".RSA", ".DSA", ".EC")):
                    continue
                data = replacements.get(name) if name in replacements else zin.read(name)
                ni = zipfile.ZipInfo(name, date_time=ZIP_DT)
                ni.create_system = 3
                ni.external_attr = info.external_attr
                if name.endswith("/") or (name.startswith("META-INF/jarjar/") and name.endswith(".jar")):
                    ni.compress_type = zipfile.ZIP_STORED
                else:
                    ni.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(ni, data)
    os.replace(tmp_dst, dst_jar)
    return hashlib.sha256(dst_jar.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("jar", type=pathlib.Path, help="Input JAR to check or patch")
    ap.add_argument("--check", action="store_true", help="Check only: 0=patched, 1=needs patch, 2=precondition mismatch")
    ap.add_argument("--target", choices=sorted(TARGET_MAP.keys()), help="Explicit target (auto-detected if omitted)")
    ap.add_argument("--output", type=pathlib.Path, help="Output JAR path (defaults to in-place update)")
    ap.add_argument("--asm-dir", help="Optional directory containing OW2 ASM 9.x JARs")
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"PRECOND_FAIL: missing JAR {args.jar}", file=sys.stderr)
        return 2

    target = detect_target(args.jar, args.target)
    if target is None:
        print(f"PRECOND_FAIL: JAR {args.jar.name} does not match expected target {args.target or '(auto)'}", file=sys.stderr)
        return 2

    rel = TARGET_MAP[target]
    with zipfile.ZipFile(args.jar, "r") as zf:
        orig_bytes = zf.read(rel)

    javac = find_java_tool("javac")
    java = find_java_tool("java")
    asm_jars = find_asm_jars(args.asm_dir)
    cp = os.pathsep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="v21_csb_") as td:
        td_path = pathlib.Path(td)
        src_file = td_path / "V21CreativeSidebarsPatcher.java"
        src_file.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
        in_cls = td_path / "in.class"
        out_cls = td_path / "out.class"
        in_cls.write_bytes(orig_bytes)

        c = subprocess.run([javac, "-cp", cp, str(src_file)], capture_output=True, text=True)
        if c.returncode != 0:
            print(f"PRECOND_FAIL: javac failed:\n{c.stderr}", file=sys.stderr)
            return 2

        mode = "check" if args.check else "patch"
        r = subprocess.run(
            [java, "-cp", f"{td_path}{os.pathsep}{cp}", "V21CreativeSidebarsPatcher", target, mode, str(in_cls), str(out_cls)],
            capture_output=True,
            text=True,
        )
        if r.stdout:
            sys.stdout.write(r.stdout)
        if r.stderr:
            sys.stderr.write(r.stderr)
        if args.check or r.returncode != 0:
            return r.returncode

        out_path = args.output if args.output else args.jar
        new_bytes = out_cls.read_bytes()
        if new_bytes == orig_bytes:
            if out_path != args.jar:
                shutil.copyfile(args.jar, out_path)
            sha = hashlib.sha256(out_path.read_bytes()).hexdigest()
            print(f"ALREADY_PATCHED {target} -> {out_path} ({out_path.stat().st_size} B, sha256={sha})")
            return 0

        sha = write_deterministic_jar(args.jar, out_path, {rel: new_bytes})
        print(f"PATCHED {target} -> {out_path} ({out_path.stat().st_size} B, sha256={sha})")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
