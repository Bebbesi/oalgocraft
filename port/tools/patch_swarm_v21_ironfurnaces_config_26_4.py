#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for IronFurnaces MC 26.4 config
spec initialization and whole-JAR ModConfigSpec$ConfigValue.get() safety.

Fixes the live server tick crash in ironfurnaces-neoforge-26.4-4.4.2.jar:
  java.lang.NullPointerException: Cannot get config value before spec is built
    at ironfurnaces.tileentity.furnaces.BlockIronFurnaceTile.getTier(...)

Root cause + belt-and-suspenders fix (ClassWriter.COMPUTE_MAXS + explicit frames,
never COMPUTE_FRAMES):
1. ironfurnaces/Config.<clinit>:
   Moves `SPEC = BUILDER.build()` from right after `disableLightupdates` (before
   setupFurnacesConfig / setupGenerationConfig / setupModdedFurnacesConfig) to
   immediately before the final RETURN of <clinit> so all 44 ConfigValue fields
   are bound to Config.SPEC instead of staying permanently unbound (spec == null).
2. ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase:
   Adds `public static Object oalgo$safeGetConfig(ModConfigSpec$ConfigValue)`
   (preserving existing PR #271/#275 `private static oalgo$safeGet(IntValue)`).
3. All 14 remaining classes calling ModConfigSpec$*Value.get() (15 sites total):
   - ironfurnaces/blocks/furnaces/BlockIronFurnaceBase (2 sites: BooleanValue + IntValue)
   - All 13 furnace BlockEntity subclasses (1 site each in getTier()):
     BlockCopperFurnaceTile, BlockCrystalFurnaceTile, BlockDiamondFurnaceTile,
     BlockEmeraldFurnaceTile, BlockGoldFurnaceTile, BlockIronFurnaceTile,
     BlockMillionFurnaceTile, BlockNetheriteFurnaceTile, BlockObsidianFurnaceTile,
     BlockSilverFurnaceTile, other/BlockAllthemodiumFurnaceTile,
     other/BlockUnobtainiumFurnaceTile, other/BlockVibraniumFurnaceTile.
   Routes every call through BlockIronFurnaceTileBase.oalgo$safeGetConfig(...)
   and verifies ZERO direct unguarded ModConfigSpec$*Value.get() calls remain
   anywhere across all classes in the JAR outside oalgo$safeGet / oalgo$safeGetConfig.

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

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21IronFurnacesConfigPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String CONFIG_CLASS = "ironfurnaces/Config.class";
    static final String BASE_TILE_CLASS = "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase.class";
    static final String BASE_TILE_OWNER = "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase";
    static final String CONFIG_VAL_OWNER = "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue";
    static final String BUILDER_OWNER = "net/neoforged/neoforge/common/ModConfigSpec$Builder";
    static final String SPEC_DESC = "Lnet/neoforged/neoforge/common/ModConfigSpec;";
    static final String BUILDER_DESC = "Lnet/neoforged/neoforge/common/ModConfigSpec$Builder;";
    static final String HELPER_NAME = "oalgo$safeGetConfig";
    static final String HELPER_DESC = "(L" + CONFIG_VAL_OWNER + ";)Ljava/lang/Object;";

    static final Set<String> CONFIG_VALUE_OWNERS = Set.of(
            "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue",
            "net/neoforged/neoforge/common/ModConfigSpec$IntValue",
            "net/neoforged/neoforge/common/ModConfigSpec$BooleanValue",
            "net/neoforged/neoforge/common/ModConfigSpec$DoubleValue",
            "net/neoforged/neoforge/common/ModConfigSpec$LongValue",
            "net/neoforged/neoforge/common/ModConfigSpec$EnumValue"
    );

    static final Map<String, Integer> EXPECTED_GUARD_SITES;
    static {
        Map<String, Integer> m = new LinkedHashMap<>();
        m.put("ironfurnaces/blocks/furnaces/BlockIronFurnaceBase.class", 2);
        m.put("ironfurnaces/tileentity/furnaces/BlockCopperFurnaceTile.class", 1);
        m.put("ironfurnaces/tileentity/furnaces/BlockCrystalFurnaceTile.class", 1);
        m.put("ironfurnaces/tileentity/furnaces/BlockDiamondFurnaceTile.class", 1);
        m.put("ironfurnaces/tileentity/furnaces/BlockEmeraldFurnaceTile.class", 1);
        m.put("ironfurnaces/tileentity/furnaces/BlockGoldFurnaceTile.class", 1);
        m.put("ironfurnaces/tileentity/furnaces/BlockIronFurnaceTile.class", 1);
        m.put("ironfurnaces/tileentity/furnaces/BlockMillionFurnaceTile.class", 1);
        m.put("ironfurnaces/tileentity/furnaces/BlockNetheriteFurnaceTile.class", 1);
        m.put("ironfurnaces/tileentity/furnaces/BlockObsidianFurnaceTile.class", 1);
        m.put("ironfurnaces/tileentity/furnaces/BlockSilverFurnaceTile.class", 1);
        m.put("ironfurnaces/tileentity/furnaces/other/BlockAllthemodiumFurnaceTile.class", 1);
        m.put("ironfurnaces/tileentity/furnaces/other/BlockUnobtainiumFurnaceTile.class", 1);
        m.put("ironfurnaces/tileentity/furnaces/other/BlockVibraniumFurnaceTile.class", 1);
        EXPECTED_GUARD_SITES = Collections.unmodifiableMap(m);
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: V21IronFurnacesConfigPatcher <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int pending = 0;
        pending += patchConfigClinit(inDir, outDir, checkOnly);
        pending += patchBaseTileHelper(inDir, outDir, checkOnly);
        pending += patchAllRemainingGetters(inDir, outDir, checkOnly);

        // Whole-JAR invariant check: verify zero unguarded ConfigValue.get() calls anywhere
        // outside our helper methods in any class (after patching, or in check mode when pending==0).
        int unguardedUnexpected = verifyWholeJarClean(inDir, outDir, checkOnly && pending > 0);
        if (unguardedUnexpected > 0) {
            System.err.println("PRECOND_FAIL: unexpected unguarded ConfigValue.get() calls=" + unguardedUnexpected);
            System.exit(RC_PRECOND_FAIL);
        }

        System.out.println("CLASS_PENDING=" + pending);
        if (checkOnly && pending > 0) {
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    private static ClassNode readClass(Path dir, String rel) throws Exception {
        Path p = dir.resolve(rel);
        if (!Files.isRegularFile(p)) {
            System.err.println("PRECOND_FAIL: missing class " + rel);
            System.exit(RC_PRECOND_FAIL);
        }
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void writeClassPreserveFrames(Path inDir, Path outDir, String rel, ClassNode cn) throws Exception {
        // Never use COMPUTE_FRAMES; COMPUTE_MAXS preserves all original StackMapTable frames verbatim.
        ClassReader orig = new ClassReader(Files.readAllBytes(inDir.resolve(rel)));
        ClassWriter cw = new ClassWriter(orig, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dst = outDir.resolve(rel);
        Files.createDirectories(dst.getParent());
        Files.write(dst, cw.toByteArray());
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn != null ? insn.getPrevious() : null;
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn != null ? insn.getNext() : null;
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static boolean isRawConfigGet(AbstractInsnNode insn) {
        if (!(insn instanceof MethodInsnNode mi)) {
            return false;
        }
        return mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && CONFIG_VALUE_OWNERS.contains(mi.owner)
                && mi.name.equals("get")
                && mi.desc.equals("()Ljava/lang/Object;");
    }

    private static boolean isSafeHelperMethod(MethodNode mn) {
        return (mn.name.equals("oalgo$safeGet") || mn.name.equals(HELPER_NAME));
    }

    // =========================================================================
    // 1. ironfurnaces/Config.<clinit>: move SPEC = BUILDER.build() to end
    // =========================================================================
    private static int patchConfigClinit(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(inDir, CONFIG_CLASS);
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            System.err.println("PRECOND_FAIL: ironfurnaces/Config missing <clinit>");
            System.exit(RC_PRECOND_FAIL);
        }

        FieldInsnNode putSpec = null;
        int putSpecCount = 0;
        int idx = 0;
        int putSpecIdx = -1;
        int setupFurnacesIdx = -1;
        int setupGenIdx = -1;
        int setupModdedIdx = -1;
        AbstractInsnNode finalReturn = null;
        int finalReturnIdx = -1;

        for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() >= 0) {
                idx++;
                if (insn instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.PUTSTATIC
                        && fi.owner.equals("ironfurnaces/Config")
                        && fi.name.equals("SPEC")
                        && fi.desc.equals(SPEC_DESC)) {
                    putSpec = fi;
                    putSpecIdx = idx;
                    putSpecCount++;
                } else if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals("ironfurnaces/Config")
                        && mi.desc.equals("()V")) {
                    if (mi.name.equals("setupFurnacesConfig")) setupFurnacesIdx = idx;
                    else if (mi.name.equals("setupGenerationConfig")) setupGenIdx = idx;
                    else if (mi.name.equals("setupModdedFurnacesConfig")) setupModdedIdx = idx;
                } else if (insn.getOpcode() == Opcodes.RETURN) {
                    finalReturn = insn;
                    finalReturnIdx = idx;
                }
            }
        }

        if (putSpecCount != 1 || putSpec == null || finalReturn == null
                || setupFurnacesIdx < 0 || setupGenIdx < 0 || setupModdedIdx < 0) {
            System.err.println("PRECOND_FAIL: Config.<clinit> structure mismatch (putSpecCount="
                    + putSpecCount + ", setupF=" + setupFurnacesIdx + ", setupG=" + setupGenIdx
                    + ", setupM=" + setupModdedIdx + ")");
            System.exit(RC_PRECOND_FAIL);
        }

        AbstractInsnNode buildCall = prevReal(putSpec);
        AbstractInsnNode getBuilder = prevReal(buildCall);
        if (!(buildCall instanceof MethodInsnNode bmi
                && bmi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && bmi.owner.equals(BUILDER_OWNER)
                && bmi.name.equals("build")
                && bmi.desc.equals("()" + SPEC_DESC))
                || !(getBuilder instanceof FieldInsnNode gfi
                && gfi.getOpcode() == Opcodes.GETSTATIC
                && gfi.owner.equals("ironfurnaces/Config")
                && gfi.name.equals("BUILDER")
                && gfi.desc.equals(BUILDER_DESC))) {
            System.err.println("PRECOND_FAIL: Config.<clinit> unexpected instructions before PUTSTATIC SPEC");
            System.exit(RC_PRECOND_FAIL);
        }

        // Already patched: SPEC = BUILDER.build() is after setupModdedFurnacesConfig and immediately before RETURN
        if (putSpecIdx > setupModdedIdx && nextReal(putSpec) == finalReturn) {
            return 0;
        }
        // Unpatched precondition: SPEC = BUILDER.build() is before setupFurnacesConfig
        if (!(putSpecIdx < setupFurnacesIdx && setupFurnacesIdx < setupGenIdx && setupGenIdx < setupModdedIdx
                && setupModdedIdx < finalReturnIdx)) {
            System.err.println("PRECOND_FAIL: Config.<clinit> unexpected ordering (putSpecIdx="
                    + putSpecIdx + ", setupF=" + setupFurnacesIdx + ", setupM=" + setupModdedIdx
                    + ", ret=" + finalReturnIdx + ")");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            return 1;
        }

        // Remove the 3 instructions from their premature location and re-insert right before final RETURN
        clinit.instructions.remove(getBuilder);
        clinit.instructions.remove(buildCall);
        clinit.instructions.remove(putSpec);
        clinit.instructions.insertBefore(finalReturn, getBuilder);
        clinit.instructions.insertBefore(finalReturn, buildCall);
        clinit.instructions.insertBefore(finalReturn, putSpec);

        writeClassPreserveFrames(inDir, outDir, CONFIG_CLASS, cn);
        return 1;
    }

    // =========================================================================
    // 2. BlockIronFurnaceTileBase: add public static oalgo$safeGetConfig(ConfigValue)
    // =========================================================================
    private static int patchBaseTileHelper(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(inDir, BASE_TILE_CLASS);
        MethodNode existing = findMethod(cn, HELPER_NAME, HELPER_DESC);
        if (existing != null) {
            if ((existing.access & (Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC)) != (Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC)) {
                System.err.println("PRECOND_FAIL: existing oalgo$safeGetConfig has wrong access flags");
                System.exit(RC_PRECOND_FAIL);
            }
            return 0;
        }
        if (checkOnly) {
            return 1;
        }

        MethodNode helper = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                HELPER_NAME, HELPER_DESC, null, null);
        InsnList hi = helper.instructions;
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();
        helper.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, "java/lang/Throwable"));
        hi.add(tryStart);
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONFIG_VAL_OWNER, "get", "()Ljava/lang/Object;", false));
        hi.add(tryEnd);
        hi.add(new InsnNode(Opcodes.ARETURN));
        hi.add(catchHandler);
        hi.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONFIG_VAL_OWNER, "getDefault", "()Ljava/lang/Object;", false));
        hi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        writeClassPreserveFrames(inDir, outDir, BASE_TILE_CLASS, cn);
        return 1;
    }

    // =========================================================================
    // 3. Patch all 14 remaining classes (15 sites) -> oalgo$safeGetConfig
    // =========================================================================
    private static int patchAllRemainingGetters(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        int pending = 0;
        for (Map.Entry<String, Integer> entry : EXPECTED_GUARD_SITES.entrySet()) {
            String rel = entry.getKey();
            int expected = entry.getValue();
            ClassNode cn = readClass(inDir, rel);

            List<AbstractMap.SimpleEntry<MethodNode, MethodInsnNode>> rawSites = new ArrayList<>();
            int patchedSites = 0;
            for (MethodNode mn : cn.methods) {
                if (isSafeHelperMethod(mn)) {
                    continue;
                }
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (isRawConfigGet(insn)) {
                        rawSites.add(new AbstractMap.SimpleEntry<>(mn, (MethodInsnNode) insn));
                    } else if (insn instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKESTATIC
                            && mi.owner.equals(BASE_TILE_OWNER)
                            && mi.name.equals(HELPER_NAME)
                            && mi.desc.equals(HELPER_DESC)) {
                        patchedSites++;
                    }
                }
            }

            if (rawSites.isEmpty() && patchedSites == expected) {
                continue;
            }
            if (patchedSites > 0 || rawSites.size() != expected) {
                System.err.println("PRECOND_FAIL: " + rel + " ConfigValue.get sites mismatch (raw="
                        + rawSites.size() + ", patched=" + patchedSites + ", expected=" + expected + ")");
                System.exit(RC_PRECOND_FAIL);
            }
            pending++;
            if (checkOnly) {
                continue;
            }
            for (AbstractMap.SimpleEntry<MethodNode, MethodInsnNode> site : rawSites) {
                site.getKey().instructions.set(
                        site.getValue(),
                        new MethodInsnNode(Opcodes.INVOKESTATIC, BASE_TILE_OWNER, HELPER_NAME, HELPER_DESC, false)
                );
            }
            writeClassPreserveFrames(inDir, outDir, rel, cn);
        }
        return pending;
    }

    // =========================================================================
    // 4. Whole-JAR scan: confirm ZERO unexpected unguarded ConfigValue.get()
    // =========================================================================
    private static int verifyWholeJarClean(Path inDir, Path outDir, boolean allowExpectedUnpatched) throws Exception {
        int unexpected = 0;
        List<Path> allClasses = new ArrayList<>();
        try (var stream = Files.walk(inDir)) {
            stream.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".class"))
                  .sorted()
                  .forEach(allClasses::add);
        }
        for (Path inFile : allClasses) {
            String rel = inDir.relativize(inFile).toString().replace('\\', '/');
            Path effective = outDir.resolve(rel);
            if (!Files.isRegularFile(effective)) {
                effective = inFile;
            }
            ClassReader cr = new ClassReader(Files.readAllBytes(effective));
            ClassNode cn = new ClassNode();
            cr.accept(cn, 0);
            int rawCount = 0;
            for (MethodNode mn : cn.methods) {
                if (isSafeHelperMethod(mn)) {
                    continue;
                }
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (isRawConfigGet(insn)) {
                        rawCount++;
                    }
                }
            }
            if (rawCount > 0) {
                if (allowExpectedUnpatched && EXPECTED_GUARD_SITES.containsKey(rel)
                        && EXPECTED_GUARD_SITES.get(rel) == rawCount) {
                    continue;
                }
                System.err.println("UNGUARDED_GET: " + rel + " count=" + rawCount);
                unexpected += rawCount;
            }
        }
        return unexpected;
    }
}
'''


def find_java_tool(name: str) -> str:
    exe = f"{name}.exe" if os.name == "nt" else name
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = pathlib.Path(java_home) / "bin" / exe
        if cand.is_file():
            return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not find {name} via JAVA_HOME or PATH")


def find_asm_classpath(explicit_dir: str | None) -> str:
    candidates: list[pathlib.Path] = []
    if explicit_dir:
        candidates.append(pathlib.Path(explicit_dir))
    env_dir = os.environ.get("ASM_DIR")
    if env_dir:
        candidates.append(pathlib.Path(env_dir))
    if os.name == "nt":
        candidates.append(pathlib.Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm")
    else:
        candidates.append(pathlib.Path("/usr/share/java"))

    for base in candidates:
        if not base.exists():
            continue
        asm_jar = None
        tree_jar = None
        for p in sorted(base.rglob("*.jar")):
            n = p.name.lower()
            if n.startswith("asm-9") and "tree" not in n and "util" not in n and "commons" not in n and "analysis" not in n:
                asm_jar = p
            elif n.startswith("asm-tree-9"):
                tree_jar = p
        if asm_jar and tree_jar:
            return os.pathsep.join([str(asm_jar), str(tree_jar)])
    raise FileNotFoundError("Could not locate OW2 ASM 9.x (asm-9*.jar and asm-tree-9*.jar); pass --asm-dir")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar_deterministic(src_jar: pathlib.Path, out_jar: pathlib.Path, replacements: dict[str, bytes]) -> None:
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            if name in replacements:
                data = replacements[name]
                compress_type = zipfile.ZIP_DEFLATED
            else:
                data = zin.read(name)
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    compress_type = zipfile.ZIP_STORED
                else:
                    compress_type = info.compress_type
            entries[name] = (data, compress_type)

    tmp_jar = out_jar.with_suffix(out_jar.suffix + ".tmp")
    with zipfile.ZipFile(tmp_jar, "w") as zout:
        for name in sorted(entries.keys()):
            data, compress_type = entries[name]
            zi = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
            zi.compress_type = compress_type
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, data, compress_type=compress_type)
    os.replace(tmp_jar, out_jar)


def compile_java_patcher(work_dir: pathlib.Path, asm_cp: str) -> pathlib.Path:
    java_src = work_dir / "V21IronFurnacesConfigPatcher.java"
    java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    classes_dir = work_dir / "classes"
    classes_dir.mkdir(parents=True, exist_ok=True)
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(classes_dir), str(java_src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        raise RuntimeError(f"javac failed with rc={proc.returncode}")
    return classes_dir


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Patch ironfurnaces-neoforge-26.4-4.4.2.jar config init & ConfigValue.get() safety.")
    ap.add_argument("jar", type=pathlib.Path, help="Path to ironfurnaces-neoforge-26.4-4.4.2.jar")
    ap.add_argument("--check", action="store_true", help="Check only (rc=0 already patched, rc=1 needs patch, rc=2 precondition fail)")
    ap.add_argument("--output", type=pathlib.Path, default=None, help="Output JAR path (defaults to in-place)")
    ap.add_argument("--asm-dir", type=str, default=None, help="Directory containing OW2 ASM 9.x JARs")
    args = ap.parse_args(argv)

    src_jar = args.jar.resolve()
    if not src_jar.is_file():
        sys.stderr.write(f"PRECOND_FAIL: missing JAR {src_jar}\n")
        return 2
    out_jar = args.output.resolve() if args.output else src_jar

    asm_cp = find_asm_classpath(args.asm_dir)
    java_exe = find_java_tool("java")

    with tempfile.TemporaryDirectory(prefix="v21_ironfurnaces_cfg_") as td:
        work = pathlib.Path(td)
        classes_dir = compile_java_patcher(work, asm_cp)
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        # Extract ALL .class files for whole-JAR invariant verification
        with zipfile.ZipFile(src_jar, "r") as zf:
            for info in zf.infolist():
                if info.is_dir() or not info.filename.endswith(".class"):
                    continue
                dest = in_dir / info.filename
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(info.filename))

        mode = "check" if args.check else "apply"
        cp = os.pathsep.join([str(classes_dir), asm_cp])
        proc = subprocess.run(
            [java_exe, "-cp", cp, "V21IronFurnacesConfigPatcher", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        if proc.returncode != 0:
            return proc.returncode

        if args.check:
            return 0

        replacements: dict[str, bytes] = {}
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            replacements[rel] = p.read_bytes()

        if replacements:
            rewrite_jar_deterministic(src_jar, out_jar, replacements)
            print(f"PATCHED {len(replacements)} classes -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")
        else:
            if out_jar != src_jar:
                shutil.copy2(src_jar, out_jar)
            print(f"ALREADY_PATCHED -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
