#!/usr/bin/env python3
"""
v23 Wave 2 Performance Optimization patcher for VS2-Suite-26.4.jar (MC 26.4).

Eliminates Valkyrien Skies 2 idle Server-thread CPU overhead when no ships exist
(3.3%-5.4% of total Server-thread CPU in Superflat Tech Lab JFR profiles
`profile_20261223_204141`, `profile_20261223_210717`, and `profile_20261223_213935`):

1. `org/valkyrienskies/mod/mixin/server/world/MixinServerLevel.postTick`:
   - Previously scanned every `ChunkHolder` in `chunkMap.getUpdatingChunkMap().values()`,
     queried `TicketStorage.getTickets`, and iterated `vs$knownChunks` 20 times/sec even
     when zero ships were loaded (35 self CPU samples = 3.3% Server thread in `213935`).
   - Adds O(1) early return right after `VSGameUtilsKt.getShipObjectWorld(serverLevel)`:
     if `shipObjectWorld != null && shipObjectWorld.getLoadedShips().isEmpty() && this.vs$knownChunks.isEmpty()`,
     return immediately. The instant any ship is created or loaded, `getLoadedShips().isEmpty()`
     becomes false and `postTick` runs normally, loading all currently-loaded chunks into
     `vs$knownChunks` and pushing terrain updates on that exact tick.

2. `org/valkyrienskies/mod/mixin/server/world/MixinServerLevel.vs$allowShipyardBlockTicking`
   and `vs$allowShipyardPositionTicking`:
   - Called on every ticking BlockEntity every tick via `Level.tickBlockEntities` ->
     `ServerLevel.shouldTickBlocksAt(long)` (1.1% Server thread).
   - Adds O(1) early return at method entry when `getShipObjectWorld() != null && getAllShips().isEmpty()`.

3. `org/valkyrienskies/mod/common/VSGameUtilsKt.isChunkInShipyard(Level, int, int)`:
   - Called on every chunk tick / SereneSeasons `RandomUpdateHandler` / `ChunkMap.onHasPlayersNearby`.
   - Adds O(1) fast-path returning `false` when `getShipObjectWorld(level).getAllShips().isEmpty()`,
     skipping `getDimensionId(level)` and `VsiShipWorld.isChunkInShipyard(...)`.

Preserves all prior VS2-Suite-26.4.jar patches (#322, #329, #355, #366, #398, krunch_idle_skip).
Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit F_FULL FrameNodes only
(never COMPUTE_FRAMES), verified with ASM BasicVerifier before writing.
Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, ZIP_STORED JiJ.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TARGET_JAR = "VS2-Suite-26.4.jar"

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), ".gradle", "caches", "modules-2", "files-2.1", "org.ow2.asm"),
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchVs2IdlePerf {
    private static final long FIXED_ZIP_TIME = 315532800000L; // 1980-01-01 00:00:00 UTC

    private static final String MIXIN_SL = "org/valkyrienskies/mod/mixin/server/world/MixinServerLevel.class";
    private static final String VS_UTILS = "org/valkyrienskies/mod/common/VSGameUtilsKt.class";

    private static final String MIXIN_SL_INTERNAL = "org/valkyrienskies/mod/mixin/server/world/MixinServerLevel";
    private static final String VSI_SERVER_WORLD = "org/valkyrienskies/core/internal/world/VsiServerShipWorld";
    private static final String VSI_SHIP_WORLD = "org/valkyrienskies/core/internal/world/VsiShipWorld";
    private static final String VSI_QSD_DESC = "()Lorg/valkyrienskies/core/internal/ships/VsiQueryableShipData;";

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = is.read(buf)) != -1) out.write(buf, 0, n);
        return out.toByteArray();
    }

    private static boolean isSigEntry(String name) {
        String u = name.toUpperCase(Locale.ROOT);
        return u.startsWith("META-INF/") && (u.endsWith(".SF") || u.endsWith(".DSA") || u.endsWith(".RSA") || u.endsWith(".EC"));
    }

    private static void verifyClass(byte[] bytecode) throws Exception {
        ClassNode check = new ClassNode();
        new ClassReader(bytecode).accept(check, 0);
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + check.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        verifyClass(bytes);
        return bytes;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static boolean hasMethodCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && min.owner.equals(owner) && min.name.equals(name)) {
                return true;
            }
        }
        return false;
    }

    private static boolean patchAllowShipyardMethod(MethodNode mn, boolean checkOnly) {
        boolean alreadyPatched = hasMethodCall(mn, VSI_SERVER_WORLD, "getAllShips")
                && hasMethodCall(mn, "java/util/Collection", "isEmpty");
        if (alreadyPatched) return false;

        boolean expected = hasMethodCall(mn, "org/valkyrienskies/mod/common/VSGameUtilsKt", "isChunkInShipyard");
        if (!expected) {
            throw new IllegalStateException("Unexpected bytecode in MixinServerLevel." + mn.name);
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: MixinServerLevel." + mn.name);
        }

        InsnList prefix = new InsnList();
        LabelNode lContPop = new LabelNode();
        LabelNode lCont = new LabelNode();

        // VsiServerShipWorld w = this.getShipObjectWorld();
        // if (w != null && ((Collection) w.getAllShips()).isEmpty()) return;
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
        prefix.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MIXIN_SL_INTERNAL, "getShipObjectWorld", "()L" + VSI_SERVER_WORLD + ";", false));
        prefix.add(new InsnNode(Opcodes.DUP));
        prefix.add(new JumpInsnNode(Opcodes.IFNULL, lContPop));
        prefix.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VSI_SERVER_WORLD, "getAllShips", VSI_QSD_DESC, true));
        prefix.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
        prefix.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
        prefix.add(new InsnNode(Opcodes.RETURN));

        prefix.add(lContPop);
        prefix.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
                MIXIN_SL_INTERNAL, Opcodes.LONG, "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable"
        }, 1, new Object[]{VSI_SERVER_WORLD}));
        prefix.add(new InsnNode(Opcodes.POP));

        prefix.add(lCont);
        prefix.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
                MIXIN_SL_INTERNAL, Opcodes.LONG, "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable"
        }, 0, new Object[0]));

        mn.instructions.insert(prefix);
        mn.localVariables = null;
        return true;
    }

    private static boolean patchPostTick(MethodNode mn, boolean checkOnly) {
        boolean alreadyPatched = hasMethodCall(mn, VSI_SERVER_WORLD, "getLoadedShips")
                && hasMethodCall(mn, "java/util/Collection", "isEmpty");
        if (alreadyPatched) return false;

        // Find ASTORE 4 right after VSGameUtilsKt.getShipObjectWorld(ServerLevel)
        AbstractInsnNode anchor = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && min.owner.equals("org/valkyrienskies/mod/common/VSGameUtilsKt")
                    && min.name.equals("getShipObjectWorld")) {
                AbstractInsnNode nxt = min.getNext();
                if (nxt instanceof VarInsnNode vin && vin.getOpcode() == Opcodes.ASTORE && vin.var == 4) {
                    anchor = nxt;
                    break;
                }
            }
        }
        if (anchor == null) {
            throw new IllegalStateException("Unexpected bytecode in MixinServerLevel.postTick (missing getShipObjectWorld -> astore 4)");
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: MixinServerLevel.postTick");
        }

        InsnList guard = new InsnList();
        LabelNode lCont = new LabelNode();

        // if (shipObjectWorld != null && shipObjectWorld.getLoadedShips().isEmpty() && this.vs$knownChunks.isEmpty()) return;
        guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, lCont));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VSI_SERVER_WORLD, "getLoadedShips", VSI_QSD_DESC, true));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, MIXIN_SL_INTERNAL, "vs$knownChunks", "Ljava/util/Map;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
        guard.add(new InsnNode(Opcodes.RETURN));

        guard.add(lCont);
        guard.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
                MIXIN_SL_INTERNAL,
                "java/util/function/BooleanSupplier",
                "org/spongepowered/asm/mixin/injection/callback/CallbackInfo",
                "net/minecraft/server/level/ServerLevel",
                VSI_SERVER_WORLD
        }, 0, new Object[0]));

        mn.instructions.insert(anchor, guard);
        mn.localVariables = null;
        return true;
    }

    private static byte[] patchMixinServerLevel(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode postTick = findMethod(cn, "postTick", "(Ljava/util/function/BooleanSupplier;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        MethodNode allowBlock = findMethod(cn, "vs$allowShipyardBlockTicking", "(JLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        MethodNode allowPos = findMethod(cn, "vs$allowShipyardPositionTicking", "(JLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (postTick == null || allowBlock == null || allowPos == null) {
            throw new IllegalStateException("Missing expected methods in MixinServerLevel");
        }

        boolean changed = false;
        changed |= patchPostTick(postTick, checkOnly);
        changed |= patchAllowShipyardMethod(allowBlock, checkOnly);
        changed |= patchAllowShipyardMethod(allowPos, checkOnly);
        return changed ? writeAndVerify(cn) : null;
    }

    private static byte[] patchVSGameUtils(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode mn = findMethod(cn, "isChunkInShipyard", "(Lnet/minecraft/world/level/Level;II)Z");
        if (mn == null) {
            throw new IllegalStateException("Missing VSGameUtilsKt.isChunkInShipyard(Level, II)Z");
        }
        boolean alreadyPatched = hasMethodCall(mn, VSI_SHIP_WORLD, "getAllShips")
                && hasMethodCall(mn, "java/util/Collection", "isEmpty");
        if (alreadyPatched) return null;

        boolean expected = hasMethodCall(mn, VSI_SHIP_WORLD, "isChunkInShipyard");
        if (!expected) {
            throw new IllegalStateException("Unexpected bytecode in VSGameUtilsKt.isChunkInShipyard");
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: VSGameUtilsKt.isChunkInShipyard");
        }

        InsnList insns = new InsnList();
        LabelNode lFalse = new LabelNode();

        // Intrinsics.checkNotNullParameter(level, "<this>");
        // VsiShipWorld w = getShipObjectWorld(level);
        // if (w == null || ((Collection) w.getAllShips()).isEmpty()) return false;
        // return w.isChunkInShipyard(chunkX, chunkZ, getDimensionId(level));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new LdcInsnNode("<this>"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "kotlin/jvm/internal/Intrinsics", "checkNotNullParameter", "(Ljava/lang/Object;Ljava/lang/String;)V", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/valkyrienskies/mod/common/VSGameUtilsKt", "getShipObjectWorld", "(Lnet/minecraft/world/level/Level;)L" + VSI_SHIP_WORLD + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VSI_SHIP_WORLD, "getAllShips", VSI_QSD_DESC, true));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/valkyrienskies/mod/common/VSGameUtilsKt", "getDimensionId", "(Lnet/minecraft/world/level/Level;)Ljava/lang/String;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VSI_SHIP_WORLD, "isChunkInShipyard", "(IILjava/lang/String;)Z", true));
        insns.add(new InsnNode(Opcodes.IRETURN));

        insns.add(lFalse);
        insns.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
                "net/minecraft/world/level/Level", Opcodes.INTEGER, Opcodes.INTEGER, VSI_SHIP_WORLD
        }, 0, new Object[0]));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions = insns;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
        return writeAndVerify(cn);
    }

    private static void rewriteJarDeterministic(Path jarPath, Map<String, byte[]> replacements) throws Exception {
        Map<String, byte[]> entries = new TreeMap<>();
        Map<String, Boolean> storedFlags = new HashMap<>();
        try (ZipFile zin = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zin.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (isSigEntry(name) || entries.containsKey(name)) continue;
                byte[] payload = replacements.get(name);
                if (payload == null) {
                    try (InputStream is = zin.getInputStream(ze)) {
                        payload = readAll(is);
                    }
                }
                entries.put(name, payload);
                boolean store = ze.isDirectory() || name.toLowerCase(Locale.ROOT).endsWith(".jar") || ze.getMethod() == ZipEntry.STORED;
                storedFlags.put(name, store);
            }
        }
        Path tmp = Files.createTempFile(jarPath.getParent(), ".v23_perf_w2_", ".jar");
        try {
            try (ZipOutputStream zout = new ZipOutputStream(Files.newOutputStream(tmp))) {
                for (Map.Entry<String, byte[]> e : entries.entrySet()) {
                    String name = e.getKey();
                    byte[] payload = e.getValue();
                    ZipEntry outE = new ZipEntry(name);
                    outE.setTime(FIXED_ZIP_TIME);
                    if (Boolean.TRUE.equals(storedFlags.get(name))) {
                        outE.setMethod(ZipEntry.STORED);
                        outE.setSize(payload.length);
                        outE.setCompressedSize(payload.length);
                        CRC32 crc = new CRC32();
                        crc.update(payload);
                        outE.setCrc(crc.getValue());
                    } else {
                        outE.setMethod(ZipEntry.DEFLATED);
                    }
                    zout.putNextEntry(outE);
                    if (payload.length > 0) zout.write(payload);
                    zout.closeEntry();
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: PatchVs2IdlePerf <check|apply> <jarPath>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path jarPath = Path.of(args[1]);

        byte[] rawMixinSl;
        byte[] rawVsUtils;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze1 = zf.getEntry(MIXIN_SL);
            ZipEntry ze2 = zf.getEntry(VS_UTILS);
            if (ze1 == null || ze2 == null) {
                System.err.println("ERROR: Missing VS2 target classes in " + jarPath);
                System.exit(2);
                return;
            }
            try (InputStream is1 = zf.getInputStream(ze1); InputStream is2 = zf.getInputStream(ze2)) {
                rawMixinSl = readAll(is1);
                rawVsUtils = readAll(is2);
            }
        }

        Map<String, byte[]> replacements = new HashMap<>();
        try {
            byte[] p1 = patchMixinServerLevel(rawMixinSl, checkOnly);
            if (p1 != null) replacements.put(MIXIN_SL, p1);
            byte[] p2 = patchVSGameUtils(rawVsUtils, checkOnly);
            if (p2 != null) replacements.put(VS_UTILS, p2);
        } catch (IllegalStateException ex) {
            System.err.println("ERROR [vs2]: " + ex.getMessage());
            System.exit(checkOnly && ex.getMessage() != null && ex.getMessage().startsWith("UNPATCHED:") ? 1 : 2);
            return;
        }

        if (replacements.isEmpty()) {
            System.out.println((checkOnly ? "OK (already patched): " : "NOOP (already patched): ") + jarPath.getFileName());
            return;
        }

        rewriteJarDeterministic(jarPath, replacements);
        System.out.println("PATCHED: " + jarPath.getFileName() + " (" + replacements.size() + " classes updated).");
    }
}
"""


def find_asm_jars(asm_dir: str | None) -> list[Path]:
    cands = [Path(asm_dir)] if asm_dir else [Path(d) for d in DEFAULT_ASM_DIRS]
    prefixes = ("asm-9.", "asm-tree-9.", "asm-commons-9.", "asm-util-9.", "asm-analysis-9.")
    for d in cands:
        if d.is_dir():
            jars = sorted(d.rglob("*.jar"))
            by_prefix: dict[str, Path] = {}
            for j in jars:
                if "-sources" in j.name or "-javadoc" in j.name:
                    continue
                for pfx in prefixes:
                    if j.name.startswith(pfx):
                        by_prefix[pfx] = j
            if all(pfx in by_prefix for pfx in ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")):
                return list(by_prefix.values())
    raise FileNotFoundError("OW2 ASM 9.x jars not found; pass --asm-dir")


def find_java_tools() -> tuple[str, str]:
    javac = shutil.which("javac")
    java = shutil.which("java")
    if javac and java:
        return javac, java
    for base in (
        Path(r"C:\oalgocraft\_build\jdk25\bin"),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin"),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.10.7-hotspot\bin"),
    ):
        if (base / "javac.exe").is_file() and (base / "java.exe").is_file():
            return str(base / "javac.exe"), str(base / "java.exe")
    raise FileNotFoundError("JDK javac/java not found")


def resolve_jar(path_arg: str) -> Path:
    p = Path(path_arg)
    if p.is_file():
        return p
    cand = p / TARGET_JAR
    if cand.is_file():
        return cand
    raise FileNotFoundError(f"Could not find {TARGET_JAR} in {p}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="v23 Wave 2 performance patcher: VS2 zero-ship fast-paths in MixinServerLevel and VSGameUtilsKt."
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", metavar="PATH", help="Mods directory or VS2-Suite-26.4.jar to patch.")
    g.add_argument("--check", metavar="PATH", help="Mods directory or VS2-Suite-26.4.jar to verify.")
    ap.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = ap.parse_args(argv)

    try:
        jar_path = resolve_jar(args.apply or args.check)
    except FileNotFoundError as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2

    mode = "check" if args.check else "apply"
    asm_jars = find_asm_jars(args.asm_dir)
    cp = os.pathsep.join(str(j) for j in asm_jars)
    javac, java = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="v23_perf_w2_") as td:
        src = Path(td) / "PatchVs2IdlePerf.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2
        r = subprocess.run([java, "-cp", td + os.pathsep + cp, "PatchVs2IdlePerf", mode, str(jar_path)], capture_output=True)
        if r.stdout:
            sys.stdout.write(r.stdout.decode("utf-8", "replace"))
        if r.stderr:
            sys.stderr.write(r.stderr.decode("utf-8", "replace"))
        return r.returncode


if __name__ == "__main__":
    sys.exit(main())
