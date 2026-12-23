#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher guarding BlockCapabilityCache.getCapability()
against NeoForge 26.4 invalid-cache IllegalStateException across 5 non-tech suites.

In NeoForge 26.4, calling BlockCapabilityCache.getCapability() after a cache's
validity predicate becomes false (e.g. neighbor unloaded, removed, or chunk
re-queued) throws IllegalStateException instead of returning null.

This patcher injects a package-local OalgoSafeCapCache.safeGet(BlockCapabilityCache)
helper (explicit FrameNodes, BasicVerifier + CheckClassAdapter verified) and
rewrites all direct BlockCapabilityCache.getCapability() calls in the target
classes to delegate through it:

  --target arsnouveau     (ArsNouveau-Suite-26.4.jar, 15 sites in 4 classes)
  --target sophisticated  (Sophisticated-Suite-26.4.jar, 2 sites in 2 classes)
  --target storageaddons  (Storage-Addons-Suite-26.4.jar, 7 sites in 4 classes)
  --target tinkers        (Tinkers-Suite-26.4.jar, 4 sites in 3 classes)
  --target twilightforest (TwilightForest-Suite-26.4.jar, 1 site in 1 class)

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes only.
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

TARGETS: dict[str, tuple[str, list[str]]] = {
    "arsnouveau": (
        "com/hollingsworth/arsnouveau/common/block/tile/OalgoSafeCapCache",
        [
            "com/hollingsworth/arsnouveau/common/block/tile/ControllerInv$SortResult.class",
            "com/hollingsworth/arsnouveau/common/block/tile/ControllerInv.class",
            "com/hollingsworth/arsnouveau/common/block/tile/CraftingLecternTile.class",
            "com/hollingsworth/arsnouveau/common/block/tile/RepositoryCatalogTile.class",
        ],
    ),
    "sophisticated": (
        "net/p3pp3rf1y/sophisticatedstorage/block/OalgoSafeCapCache",
        [
            "net/p3pp3rf1y/sophisticatedstorage/block/StorageIOBlockEntity.class",
            "net/p3pp3rf1y/sophisticatedstorage/upgrades/hopper/HopperUpgradeWrapper$ItemHandlerTarget.class",
        ],
    ),
    "storageaddons": (
        "me/desht/modularrouters/logic/OalgoSafeCapCache",
        [
            "com/tom/storagemod/inventory/PlatformInventoryAccess$BlockInventoryAccess.class",
            "de/maxhenkel/pipez/blocks/tileentity/PipeTileEntity$Connection.class",
            "me/desht/modularrouters/logic/ModuleTarget.class",
            "me/desht/modularrouters/logic/compiled/CompiledVacuumModule.class",
        ],
    ),
    "tinkers": (
        "slimeknights/tconstruct/library/utils/OalgoSafeCapCache",
        [
            "slimeknights/tconstruct/library/utils/BlockCapabilitySource.class",
            "slimeknights/tconstruct/smeltery/block/entity/ChannelBlockEntity.class",
            "slimeknights/tconstruct/smeltery/block/entity/FaucetBlockEntity.class",
        ],
    ),
    "twilightforest": (
        "twilightforest/util/OalgoSafeCapCache",
        [
            "twilightforest/util/BlockCapabilityDirectionalCache.class",
        ],
    ),
}

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class V23NonTechCapCachePatcher implements Opcodes {
    private static final String BCC = "net/neoforged/neoforge/capabilities/BlockCapabilityCache";
    private static final String BCC_DESC = "L" + BCC + ";";
    private static final String SAFE_GET_DESC = "(" + BCC_DESC + ")Ljava/lang/Object;";
    private static final String ISE = "java/lang/IllegalStateException";

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: V23NonTechCapCachePatcher <mode> <dir> <helperInternal> <classEntry>...");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
        Path dir = Path.of(args[1]);
        String helperInternal = args[2];
        byte[] expectedHelper = buildHelperClass(helperInternal);
        verifyClassBytes(helperInternal, expectedHelper);

        int pending = 0;
        Path helperPath = dir.resolve(helperInternal + ".class");
        boolean helperMatches = Files.isRegularFile(helperPath)
                && Arrays.equals(Files.readAllBytes(helperPath), expectedHelper);
        if (!helperMatches) {
            pending++;
            if (apply) {
                Files.createDirectories(helperPath.getParent());
                Files.write(helperPath, expectedHelper);
            }
        }

        int rewrittenCalls = 0;
        for (int i = 3; i < args.length; i++) {
            String entry = args[i];
            Path p = dir.resolve(entry);
            if (!Files.isRegularFile(p)) {
                System.err.println("Missing class: " + entry);
                System.exit(2);
            }
            ClassReader cr = new ClassReader(Files.readAllBytes(p));
            ClassNode cn = new ClassNode();
            cr.accept(cn, 0);
            int[] counts = rewriteClass(cn, helperInternal);
            int directCalls = counts[0];
            int helperCalls = counts[1];
            if (directCalls == 0 && helperCalls == 0) {
                System.err.println("Expected BlockCapabilityCache.getCapability call in " + entry);
                System.exit(2);
            }
            if (directCalls > 0) {
                pending += directCalls;
                rewrittenCalls += directCalls;
                if (apply) {
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] out = cw.toByteArray();
                    verifyClassBytes(cn.name, out);
                    Files.write(p, out);
                }
            }
        }

        if (!apply) {
            System.exit(pending > 0 ? 1 : 0);
        }
        System.out.println("ASM_REWRITTEN_CALLS=" + rewrittenCalls + " HELPER_WRITTEN=" + (!helperMatches));
    }

    private static byte[] buildHelperClass(String internalName) {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = internalName;
        cn.superName = "java/lang/Object";

        MethodNode init = new MethodNode(ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(RETURN));
        cn.methods.add(init);

        MethodNode safeGet = new MethodNode(ACC_PUBLIC | ACC_STATIC, "safeGet", SAFE_GET_DESC, null, null);
        LabelNode lTry = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        safeGet.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lTryEnd, lCatch, ISE));

        safeGet.instructions.add(new VarInsnNode(ALOAD, 0));
        safeGet.instructions.add(new JumpInsnNode(IFNONNULL, lTry));
        safeGet.instructions.add(new InsnNode(ACONST_NULL));
        safeGet.instructions.add(new InsnNode(ARETURN));
        safeGet.instructions.add(lTry);
        safeGet.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
        safeGet.instructions.add(new VarInsnNode(ALOAD, 0));
        safeGet.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, BCC, "getCapability", "()Ljava/lang/Object;", false));
        safeGet.instructions.add(lTryEnd);
        safeGet.instructions.add(new InsnNode(ARETURN));
        safeGet.instructions.add(lCatch);
        safeGet.instructions.add(new FrameNode(F_SAME1, 0, null, 1, new Object[] {ISE}));
        safeGet.instructions.add(new InsnNode(POP));
        safeGet.instructions.add(new InsnNode(ACONST_NULL));
        safeGet.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(safeGet);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static int[] rewriteClass(ClassNode cn, String helperInternal) {
        int direct = 0;
        int alreadyGuarded = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null) {
                continue;
            }
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi) {
                    if (BCC.equals(mi.owner)
                            && "getCapability".equals(mi.name)
                            && "()Ljava/lang/Object;".equals(mi.desc)) {
                        mi.setOpcode(INVOKESTATIC);
                        mi.owner = helperInternal;
                        mi.name = "safeGet";
                        mi.desc = SAFE_GET_DESC;
                        mi.itf = false;
                        direct++;
                    } else if (helperInternal.equals(mi.owner)
                            && "safeGet".equals(mi.name)
                            && SAFE_GET_DESC.equals(mi.desc)) {
                        alreadyGuarded++;
                    }
                }
            }
        }
        return new int[] {direct, alreadyGuarded};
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


def run_asm(
    mode: str, work_dir: pathlib.Path, helper_internal: str, entries: list[str], asm_dir: str | None
) -> int:
    asm_jars = find_asm_jars(asm_dir)
    javac, java = find_jdk_bin()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work_dir / "V23NonTechCapCachePatcher.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
    comp = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
    if comp.returncode != 0:
        sys.stderr.write(comp.stdout + comp.stderr)
        return 2
    run_cp = str(work_dir) + os.pathsep + cp
    res = subprocess.run(
        [java, "-cp", run_cp, "V23NonTechCapCachePatcher", mode, str(work_dir), helper_internal, *entries],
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


def rewrite_jar_deterministic(
    jar_path: pathlib.Path, replacements: dict[str, bytes], additions: dict[str, bytes]
) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".v23_capcache_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if is_sig_entry(info.filename):
                    continue
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = additions.get(info.filename)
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
            for name in sorted(additions):
                if name in seen:
                    continue
                new_info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                new_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(new_info, additions[name])
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Guard BlockCapabilityCache.getCapability() against IllegalStateException in non-tech suites"
    )
    parser.add_argument("--target", required=True, choices=sorted(TARGETS), help="Mod suite target")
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

    helper_internal, required_entries = TARGETS[args.target]
    helper_entry = helper_internal + ".class"

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for req in required_entries:
            if req not in names:
                print(f"ERROR: {jar_path.name} missing {req} for target {args.target}", file=sys.stderr)
                return 2
        extracted = {req: zf.read(req) for req in required_entries}
        existing_helper = zf.read(helper_entry) if helper_entry in names else None

    with tempfile.TemporaryDirectory(prefix=f"v23_capcache_{args.target}_") as td:
        work_dir = pathlib.Path(td)
        for entry, raw in extracted.items():
            out = work_dir / entry
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(raw)
        if existing_helper is not None:
            hout = work_dir / helper_entry
            hout.parent.mkdir(parents=True, exist_ok=True)
            hout.write_bytes(existing_helper)

        rc_check = run_asm("check", work_dir, helper_internal, required_entries, args.asm_dir)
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

        rc_apply = run_asm("apply", work_dir, helper_internal, required_entries, args.asm_dir)
        if rc_apply != 0:
            return 2

        replacements: dict[str, bytes] = {}
        for entry, orig in extracted.items():
            updated = (work_dir / entry).read_bytes()
            if updated != orig:
                replacements[entry] = updated
        additions: dict[str, bytes] = {}
        helper_bytes = (work_dir / helper_entry).read_bytes()
        if existing_helper != helper_bytes:
            additions[helper_entry] = helper_bytes

        rewrite_jar_deterministic(jar_path, replacements, additions)
        print(f"{jar_path.name} [{args.target}]: guarded {len(replacements)} class(es)")
        return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
