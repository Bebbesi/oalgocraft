#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher guarding remaining unguarded
ItemAccess.forStack(ItemStack) callsites against null/empty ItemStacks in MC 26.4.

NeoForge 26.4's ItemAccess.forStack(ItemStack) throws
IllegalArgumentException("Expected stack to be non-empty.") when passed ItemStack.EMPTY.
This v23 patcher adds early `if (stack == null || stack.isEmpty()) return <default>;`
guards (before any ThreadLocal context push or capability lookup) to the remaining
unguarded non-tech/storage/space callsites:

  --target storagenetwork (StorageNetwork-Suite-26.4.jar, preserves v21 CapabilityUtil):
      - com/lothrazar/storagenetwork/compat/CradleAdapterDefault:
          accepts(ItemStack) -> false
          wrap(ItemStack, TileCradle) -> null
  --target adastra (AdAstra-Suite-26.4.jar, preserves v21 ContainerWidget fixes):
      - earth/terrarium/common_storage_lib/energy/lookup/EnergyItemLookup:
          find(ItemStack, ItemContext) -> null
      - earth/terrarium/common_storage_lib/fluid/lookup/FluidItemLookup:
          find(ItemStack, ItemContext) -> null
      - earth/terrarium/common_storage_lib/item/lookup/ItemItemLookup:
          find(ItemStack, ItemContext) -> null

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes only,
with BasicVerifier + CheckClassAdapter.verify before emitting modified class bytes.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

TARGETS: dict[str, list[str]] = {
    "storagenetwork": [
        "com/lothrazar/storagenetwork/compat/CradleAdapterDefault.class",
    ],
    "adastra": [
        "earth/terrarium/common_storage_lib/energy/lookup/EnergyItemLookup.class",
        "earth/terrarium/common_storage_lib/fluid/lookup/FluidItemLookup.class",
        "earth/terrarium/common_storage_lib/item/lookup/ItemItemLookup.class",
    ],
}

JAVA_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class V23ItemAccessEmptyGuardPatcher implements Opcodes {
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM_ACCESS = "net/neoforged/neoforge/transfer/access/ItemAccess";

    private static final String CLS_CRADLE =
            "com/lothrazar/storagenetwork/compat/CradleAdapterDefault";
    private static final String CLS_CSL_ENERGY =
            "earth/terrarium/common_storage_lib/energy/lookup/EnergyItemLookup";
    private static final String CLS_CSL_FLUID =
            "earth/terrarium/common_storage_lib/fluid/lookup/FluidItemLookup";
    private static final String CLS_CSL_ITEM =
            "earth/terrarium/common_storage_lib/item/lookup/ItemItemLookup";

    private static final String ITEM_CONTEXT_DESC =
            "Learth/terrarium/common_storage_lib/context/ItemContext;";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: V23ItemAccessEmptyGuardPatcher <target> <check|apply> <dir>");
            System.exit(2);
        }
        String target = args[0];
        boolean apply = "apply".equals(args[1]);
        if (!apply && !"check".equals(args[1])) {
            System.err.println("Unknown mode: " + args[1]);
            System.exit(2);
        }
        Path dir = Path.of(args[2]);
        int pending = processTarget(target, dir, apply);
        if (!apply) {
            System.exit(pending > 0 ? 1 : 0);
        }
        System.out.println("ASM_PATCHED_METHODS=" + pending);
    }

    private static int processTarget(String target, Path dir, boolean apply) throws Exception {
        List<String> classes = switch (target) {
            case "storagenetwork" -> List.of(CLS_CRADLE);
            case "adastra" -> List.of(CLS_CSL_ENERGY, CLS_CSL_FLUID, CLS_CSL_ITEM);
            default -> throw new IllegalArgumentException("Unknown target: " + target);
        };
        int totalPatched = 0;
        for (String internalName : classes) {
            Path p = dir.resolve(internalName + ".class");
            if (!Files.isRegularFile(p)) {
                System.err.println("Missing class: " + internalName);
                System.exit(2);
            }
            ClassReader cr = new ClassReader(Files.readAllBytes(p));
            ClassNode cn = new ClassNode();
            cr.accept(cn, 0);
            int n = patchClass(cn);
            totalPatched += n;
            if (apply && n > 0) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                byte[] out = cw.toByteArray();
                verifyClassBytes(internalName, out);
                Files.write(p, out);
            }
        }
        return totalPatched;
    }

    private static void verifyClassBytes(String internalName, byte[] bytecode) throws Exception {
        ClassReader cr = new ClassReader(bytecode);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
        ClassNode verifyNode = new ClassNode();
        cr.accept(verifyNode, 0);
        for (MethodNode mn : verifyNode.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(verifyNode.name, mn);
        }
    }

    private static int patchClass(ClassNode cn) {
        int patched = 0;
        switch (cn.name) {
            case CLS_CRADLE -> {
                patched += guardEntry(cn, "accepts", "(L" + ITEM_STACK + ";)Z", 1);
                patched += guardEntry(
                        cn,
                        "wrap",
                        "(L" + ITEM_STACK + ";Lcom/lothrazar/storagenetwork/block/cradle/TileCradle;)"
                                + "Lcom/lothrazar/storagenetwork/api/capabilities/CapabilityConnectable;",
                        1);
            }
            case CLS_CSL_ENERGY -> {
                patched += guardEntry(
                        cn,
                        "find",
                        "(L" + ITEM_STACK + ";" + ITEM_CONTEXT_DESC + ")"
                                + "Learth/terrarium/common_storage_lib/storage/base/ValueStorage;",
                        1);
            }
            case CLS_CSL_FLUID, CLS_CSL_ITEM -> {
                patched += guardEntry(
                        cn,
                        "find",
                        "(L" + ITEM_STACK + ";" + ITEM_CONTEXT_DESC + ")"
                                + "Learth/terrarium/common_storage_lib/storage/base/CommonStorage;",
                        1);
            }
            default -> throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        return patched;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        System.err.println("Missing method: " + cn.name + "#" + name + desc);
        System.exit(2);
        return null;
    }

    private static boolean hasEmptyCheckBeforeForStack(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (ITEM_STACK.equals(mi.owner) && "isEmpty".equals(mi.name) && "()Z".equals(mi.desc)) {
                    return true;
                }
                if (ITEM_ACCESS.equals(mi.owner) && "forStack".equals(mi.name)) {
                    return false;
                }
            }
        }
        System.err.println("Expected ItemAccess.forStack in " + mn.name + mn.desc);
        System.exit(2);
        return false;
    }

    private static void addDefaultReturn(InsnList il, Type retType) {
        switch (retType.getSort()) {
            case Type.VOID -> il.add(new InsnNode(RETURN));
            case Type.BOOLEAN, Type.BYTE, Type.CHAR, Type.SHORT, Type.INT -> {
                il.add(new InsnNode(ICONST_0));
                il.add(new InsnNode(IRETURN));
            }
            case Type.LONG -> {
                il.add(new InsnNode(LCONST_0));
                il.add(new InsnNode(LRETURN));
            }
            case Type.FLOAT -> {
                il.add(new InsnNode(FCONST_0));
                il.add(new InsnNode(FRETURN));
            }
            case Type.DOUBLE -> {
                il.add(new InsnNode(DCONST_0));
                il.add(new InsnNode(DRETURN));
            }
            case Type.OBJECT, Type.ARRAY -> {
                il.add(new InsnNode(ACONST_NULL));
                il.add(new InsnNode(ARETURN));
            }
            default -> throw new IllegalStateException("Unsupported return type: " + retType);
        }
    }

    private static int guardEntry(ClassNode cn, String name, String desc, int stackSlot) {
        MethodNode mn = requireMethod(cn, name, desc);
        if (hasEmptyCheckBeforeForStack(mn)) {
            return 0;
        }
        Type retType = Type.getReturnType(desc);
        LabelNode lEmpty = new LabelNode();
        LabelNode lCont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, stackSlot));
        guard.add(new JumpInsnNode(IFNULL, lEmpty));
        guard.add(new VarInsnNode(ALOAD, stackSlot));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        guard.add(new JumpInsnNode(IFEQ, lCont));
        guard.add(lEmpty);
        guard.add(new FrameNode(F_SAME, 0, null, 0, null));
        addDefaultReturn(guard, retType);
        guard.add(lCont);
        guard.add(new FrameNode(F_SAME, 0, null, 0, null));
        mn.instructions.insert(guard);
        return 1;
    }
}
"""


def find_asm_jars(asm_dir: str | None = None) -> list[pathlib.Path]:
    required_prefixes = ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")
    if not asm_dir:
        env_cp = os.environ.get("OALGO_ASM_CP", "").strip()
        if env_cp:
            parts = [pathlib.Path(p) for p in env_cp.split(os.pathsep) if p.strip()]
            if all(p.is_file() for p in parts) and len(parts) >= 4:
                return parts

    repo_root = pathlib.Path(__file__).resolve().parents[2]
    search_roots: list[pathlib.Path] = []
    if asm_dir:
        search_roots.append(pathlib.Path(asm_dir))
    else:
        local_app = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app:
            search_roots.append(
                pathlib.Path(local_app) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"
            )
        search_roots.extend(
            [
                pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
                repo_root.parent / "_build",
            ]
        )

    for root in search_roots:
        if not root.is_dir():
            continue
        by_prefix: dict[str, pathlib.Path] = {}
        for candidate in sorted(root.rglob("asm*.jar")):
            name = candidate.name
            if "-sources" in name or "-javadoc" in name:
                continue
            for pfx in required_prefixes:
                if name.startswith(pfx):
                    by_prefix[pfx] = candidate
        if all(pfx in by_prefix for pfx in required_prefixes):
            return [by_prefix[pfx] for pfx in required_prefixes]

    raise RuntimeError("Could not locate OW2 ASM 9.x jars (asm, asm-tree, asm-util, asm-analysis)")


def find_jdk_bin() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME", "").strip()
    if java_home:
        javac = pathlib.Path(java_home) / "bin" / ("javac.exe" if os.name == "nt" else "javac")
        java = pathlib.Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java")
        if javac.is_file() and java.is_file():
            return str(javac), str(java)
    javac_path = shutil.which("javac")
    java_path = shutil.which("java")
    if javac_path and java_path:
        return javac_path, java_path
    repo_root = pathlib.Path(__file__).resolve().parents[2]
    for base in (
        repo_root.parent / "_build" / "jdk25" / "bin",
        pathlib.Path(r"C:\oalgocraft\_build\jdk25\bin"),
    ):
        javac = base / ("javac.exe" if os.name == "nt" else "javac")
        java = base / ("java.exe" if os.name == "nt" else "java")
        if javac.is_file() and java.is_file():
            return str(javac), str(java)
    raise RuntimeError("Could not locate javac/java on PATH, JAVA_HOME, or _build/jdk25")


def run_asm(target: str, mode: str, work_dir: pathlib.Path, asm_dir: str | None) -> int:
    asm_jars = find_asm_jars(asm_dir)
    javac, java = find_jdk_bin()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work_dir / "V23ItemAccessEmptyGuardPatcher.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
    comp = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
    if comp.returncode != 0:
        sys.stderr.write(comp.stdout + comp.stderr)
        return 2
    run_cp = str(work_dir) + os.pathsep + cp
    res = subprocess.run(
        [java, "-cp", run_cp, "V23ItemAccessEmptyGuardPatcher", target, mode, str(work_dir)],
        capture_output=True,
        text=True,
    )
    if res.stdout:
        sys.stdout.write(res.stdout)
    if res.stderr:
        sys.stderr.write(res.stderr)
    return res.returncode


def is_sig_entry(name: str) -> bool:
    if not name.startswith("META-INF/"):
        return False
    up = name.upper()
    return up.endswith(".SF") or up.endswith(".RSA") or up.endswith(".DSA") or up.endswith(".EC")


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".v23_ia_guard_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if is_sig_entry(info.filename):
                    continue
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                new_info.compress_type = (
                    zipfile.ZIP_STORED
                    if (info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"))
                    else info.compress_type
                )
                new_info.external_attr = info.external_attr
                new_info.create_system = info.create_system
                new_info.comment = info.comment
                new_info.extra = info.extra
                zout.writestr(new_info, data)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Guard remaining ItemAccess.forStack(ItemStack) callsites against null/empty ItemStacks"
    )
    parser.add_argument("--target", required=True, choices=sorted(TARGETS), help="Mod target")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply guards deterministically in-place")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x jars")
    parser.add_argument("jar", type=pathlib.Path, help="Path to target JAR")
    args = parser.parse_args(argv)

    jar_path: pathlib.Path = args.jar
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    required_entries = TARGETS[args.target]
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for req in required_entries:
            if req not in names:
                print(f"ERROR: {jar_path.name} missing {req} for target {args.target}", file=sys.stderr)
                return 2
        extracted = {req: zf.read(req) for req in required_entries}

    with tempfile.TemporaryDirectory(prefix=f"v23_ia_guard_{args.target}_") as td:
        work_dir = pathlib.Path(td)
        for entry, raw in extracted.items():
            out = work_dir / entry
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(raw)

        rc_check = run_asm(args.target, "check", work_dir, args.asm_dir)
        if rc_check not in (0, 1):
            return 2
        pending = rc_check == 1

        if args.check:
            status = "pending" if pending else "up-to-date"
            print(f"{jar_path.name} [{args.target}]: {status}")
            return 1 if pending else 0

        if not pending:
            print(f"{jar_path.name} [{args.target}]: already up-to-date")
            return 0

        rc_apply = run_asm(args.target, "apply", work_dir, args.asm_dir)
        if rc_apply != 0:
            return 2

        replacements: dict[str, bytes] = {}
        for entry, orig in extracted.items():
            updated = (work_dir / entry).read_bytes()
            if updated != orig:
                replacements[entry] = updated

        rewrite_jar_deterministic(jar_path, replacements)
        print(f"{jar_path.name} [{args.target}]: guarded {len(replacements)} class(es)")
        return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
