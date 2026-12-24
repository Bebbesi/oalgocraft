#!/usr/bin/env python3
"""Swarm Run 3 (MC 26.4 / NeoForge 26.4.0.32-beta) dynamic-pack regen patcher & verifier.

Deterministic, idempotent --apply / --check script fixing the 4 non-blocking
Moonlight / Amendments dynamic-pack regeneration ERRORs (plus the 3 resulting
MaterialBaker WARNs on Tinkers' Construct way signs):

Bytecode fixes (OW2 ASM 9.x, ClassWriter.COMPUTE_MAXS + explicit FrameNodes):
  1. moonlight-26.1.2-4.4.3-neoforge.jar:
     - net/mehvahdjukaar/moonlight/api/resources/RPUtils:
       Adds private static helper oalgocraft$stripTextureRefs(Set<String>) -> Set<String>
       and calls it on the result of findAllResourcesInJsonRecursive(textures) inside
       findAllTexturesInModelRecursive(ResourceManager, String).
       Model JSONs such as Tinkers' Construct's *_sign.json declare
       {"layer0": "tconstruct:item/wood/<wood>_sign", "particle": "#layer0"}.
       Previously Moonlight inserted "#layer0" into TextureCache (a ConcurrentHashMap
       key set), where iteration picked "#layer0" first and Identifier.parse("#layer0")
       threw IdentifierException (3 ERRORs + 3 MaterialBaker WARNs for
       supplementaries:item/way_signs/tconstruct/way_sign_{enderbark,greenheart,skyroot}).
       Filtering null, empty, and "#"-prefixed texture variable references fixes all 3
       and also lets models containing only variable references recurse to their parent.
  2. amendments-26.1.2-3.1.1-neoforge.jar:
     - net/mehvahdjukaar/amendments/client/ClientResourceGenerator.generateDoubleCakesAssets:
       Immediately after resolving dcId = Utils.getID(t.getBlockOfThis("double_cake")),
       skips the cake (branches to the existing loop-continue label before
       findFirstBlockTextureLocation) when
       sink.alreadyHasAssetAtLocation(manager, dcId, ResType.BLOCKSTATES) is true.
       Mods like Dungeon's Delight already ship custom Amendments double-cake assets
       (assets/amendments/blockstates/dungeonsdelight/double_monster_cake.json plus
       models/textures) for cakes whose single 32x32 model lacks _top/_side/_bottom
       texture names; skipping regeneration prevents FileNotFoundException.

Packaging safety:
  - Does not touch supplementaries-26.1.2-4.0.3-neoforge.jar or any other jar.
  - Preserves ZipEntry compression method (including STORED + size + CRC32 on any
    STORED nested .jar entries) and only rewrites a jar when bytes actually change.
  - Strips META-INF/*.SF, *.RSA, *.DSA, *.EC signature entries and manifest digests
    if any are present.

Usage:
  python port/tools/patch_swarm_run3_dynpack_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python port/tools/patch_swarm_run3_dynpack_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import is_signature_entry

ML_JAR = "moonlight-26.1.2-4.4.3-neoforge.jar"
AMEND_JAR = "amendments-26.1.2-3.1.1-neoforge.jar"

TARGET_JARS = (ML_JAR, AMEND_JAR)
TARGET_SET = set(TARGET_JARS)

JAVA_PATCHER_SOURCE = r"""
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Pattern;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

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
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmRun3DynpackPatcher {
    private static final String ML_JAR = "moonlight-26.1.2-4.4.3-neoforge.jar";
    private static final String AMEND_JAR = "amendments-26.1.2-3.1.1-neoforge.jar";

    private static final String ML_RPUTILS = "net/mehvahdjukaar/moonlight/api/resources/RPUtils.class";
    private static final String RPUTILS_OWNER = "net/mehvahdjukaar/moonlight/api/resources/RPUtils";
    private static final String HELPER_NAME = "oalgocraft$stripTextureRefs";
    private static final String HELPER_DESC = "(Ljava/util/Set;)Ljava/util/Set;";

    private static final String AMEND_CRG = "net/mehvahdjukaar/amendments/client/ClientResourceGenerator.class";

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: SwarmRun3DynpackPatcher <apply|check> <jar>...");
            System.exit(2);
        }
        String mode = args[0];
        if (!"apply".equals(mode) && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }
        boolean apply = "apply".equals(mode);
        int problems = 0;

        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            String jarName = jarPath.getFileName().toString();
            if (ML_JAR.equals(jarName) || AMEND_JAR.equals(jarName)) {
                problems += processJar(jarPath, jarName, apply);
            }
        }
        if (problems > 0) {
            System.exit(1);
        }
    }

    private static int processJar(Path jarPath, String jarName, boolean apply) throws IOException {
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        boolean hasSignatures = false;
        int problems = 0;

        try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
            Enumeration<? extends ZipEntry> entries = zf.entries();
            while (entries.hasMoreElements()) {
                if (isSignatureEntry(entries.nextElement().getName())) {
                    hasSignatures = true;
                }
            }
            if (ML_JAR.equals(jarName)) {
                problems += handleEntry(zf, jarName, ML_RPUTILS, apply, replacements,
                    SwarmRun3DynpackPatcher::patchRPUtils);
            } else if (AMEND_JAR.equals(jarName)) {
                problems += handleEntry(zf, jarName, AMEND_CRG, apply, replacements,
                    SwarmRun3DynpackPatcher::patchClientResourceGenerator);
            }
        }

        if (!apply || (replacements.isEmpty() && !hasSignatures)) {
            return problems;
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmdyn.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8);
                 ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp), StandardCharsets.UTF_8)) {
                Enumeration<? extends ZipEntry> entries = zf.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry in = entries.nextElement();
                    String name = in.getName();
                    if (isSignatureEntry(name)) {
                        continue;
                    }
                    byte[] data = replacements.get(name);
                    if (data == null) {
                        data = readEntry(zf, in);
                    }
                    if (hasSignatures && "META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    ZipEntry out = new ZipEntry(name);
                    if (in.getLastModifiedTime() != null) {
                        out.setLastModifiedTime(in.getLastModifiedTime());
                    } else if (in.getTime() != -1L) {
                        out.setTime(in.getTime());
                    }
                    if (in.getComment() != null) {
                        out.setComment(in.getComment());
                    }
                    if (in.getExtra() != null) {
                        out.setExtra(in.getExtra());
                    }
                    if (in.getMethod() == ZipEntry.STORED) {
                        out.setMethod(ZipEntry.STORED);
                        out.setSize(data.length);
                        out.setCompressedSize(data.length);
                        CRC32 crc = new CRC32();
                        crc.update(data);
                        out.setCrc(crc.getValue());
                    } else {
                        out.setMethod(ZipEntry.DEFLATED);
                    }
                    zos.putNextEntry(out);
                    if (data.length > 0) {
                        zos.write(data);
                    }
                    zos.closeEntry();
                }
            }
            moveReplace(tmp, jarPath);
            System.out.println("ASM-patched " + jarName + " (" + String.join(", ", replacements.keySet()) + ")");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return problems;
    }

    @FunctionalInterface
    private interface BytePatcher {
        byte[] patch(byte[] original) throws IOException;
    }

    private static int handleEntry(
        ZipFile zf,
        String jarName,
        String entryName,
        boolean apply,
        Map<String, byte[]> replacements,
        BytePatcher patcher
    ) throws IOException {
        ZipEntry ze = zf.getEntry(entryName);
        if (ze == null) {
            System.err.println("MISSING_CLASS: " + jarName + " :: " + entryName);
            return 1;
        }
        byte[] orig = readEntry(zf, ze);
        try {
            byte[] updated = patcher.patch(orig);
            if (updated != null) {
                if (apply) {
                    verifyClassStructure(updated, jarName + " :: " + entryName);
                    replacements.put(entryName, updated);
                } else {
                    System.err.println("UNPATCHED_CLASS: " + jarName + " :: " + entryName);
                    return 1;
                }
            } else if (!apply) {
                verifyClassStructure(orig, jarName + " :: " + entryName);
            }
            return 0;
        } catch (RuntimeException ex) {
            System.err.println("PATCH_ERROR: " + jarName + " :: " + entryName + " -> " + ex.getMessage());
            return 1;
        }
    }

    private static void verifyClassStructure(byte[] classBytes, String label) {
        try {
            ClassReader cr = new ClassReader(classBytes);
            ClassWriter cw = new ClassWriter(0);
            cr.accept(new CheckClassAdapter(cw, true), 0);
        } catch (RuntimeException ex) {
            throw new IllegalStateException("CheckClassAdapter failed for " + label + ": " + ex.getMessage(), ex);
        }
    }

    // --- 1. Moonlight RPUtils: strip null/empty/'#'-prefixed texture variable refs ---

    private static byte[] patchRPUtils(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        MethodNode findTextures = findMethod(
            cn,
            "findAllTexturesInModelRecursive",
            "(Lnet/minecraft/server/packs/resources/ResourceManager;Ljava/lang/String;)Ljava/util/List;");
        if (findTextures == null) {
            throw new IllegalStateException("Missing RPUtils.findAllTexturesInModelRecursive");
        }

        boolean hasHelper = findMethod(cn, HELPER_NAME, HELPER_DESC) != null;
        boolean hasCall = false;
        MethodInsnNode targetCall = null;

        List<AbstractInsnNode> ops = realInsns(findTextures.instructions);
        for (int i = 0; i < ops.size(); i++) {
            AbstractInsnNode n = ops.get(i);
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && RPUTILS_OWNER.equals(mi.owner)) {
                if (HELPER_NAME.equals(mi.name) && HELPER_DESC.equals(mi.desc)) {
                    hasCall = true;
                } else if ("findAllResourcesInJsonRecursive".equals(mi.name)
                        && "(Lcom/google/gson/JsonElement;)Ljava/util/Set;".equals(mi.desc)) {
                    targetCall = mi;
                }
            }
        }

        if (hasHelper && hasCall) {
            return null;
        }
        if (targetCall == null) {
            throw new IllegalStateException("Could not locate findAllResourcesInJsonRecursive call");
        }

        if (!hasHelper) {
            cn.methods.add(buildStripTextureRefsHelper());
        }
        if (!hasCall) {
            findTextures.instructions.insert(
                targetCall,
                new MethodInsnNode(Opcodes.INVOKESTATIC, RPUTILS_OWNER, HELPER_NAME, HELPER_DESC, false));
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static MethodNode buildStripTextureRefsHelper() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            HELPER_NAME,
            HELPER_DESC,
            "(Ljava/util/Set<Ljava/lang/String;>;)Ljava/util/Set<Ljava/lang/String;>;",
            null);
        InsnList il = mn.instructions;
        LabelNode loop = new LabelNode();
        LabelNode done = new LabelNode();

        // LinkedHashSet<String> out = new LinkedHashSet<>();
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/LinkedHashSet"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/LinkedHashSet", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // Iterator<String> it = set.iterator();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // while (it.hasNext()) { ... }
        il.add(loop);
        il.add(new FrameNode(
            Opcodes.F_APPEND,
            2,
            new Object[] {"java/util/LinkedHashSet", "java/util/Iterator"},
            0,
            null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, loop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, loop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new LdcInsnNode("#"));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, loop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));

        il.add(done);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 2;
        mn.maxLocals = 4;
        return mn;
    }

    // --- 2. Amendments ClientResourceGenerator: skip double cake if blockstate already exists ---

    private static byte[] patchClientResourceGenerator(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        MethodNode mn = findMethod(
            cn,
            "generateDoubleCakesAssets",
            "(Lnet/minecraft/server/packs/resources/ResourceManager;"
                + "Lnet/mehvahdjukaar/moonlight/api/resources/pack/ResourceSink;)V");
        if (mn == null) {
            throw new IllegalStateException("Missing ClientResourceGenerator.generateDoubleCakesAssets");
        }

        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        for (AbstractInsnNode n : ops) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "net/mehvahdjukaar/moonlight/api/resources/pack/ResourceSink".equals(mi.owner)
                    && "alreadyHasAssetAtLocation".equals(mi.name)
                    && ("(Lnet/minecraft/server/packs/resources/ResourceManager;"
                        + "Lnet/minecraft/resources/Identifier;"
                        + "Lnet/mehvahdjukaar/moonlight/api/resources/ResType;)Z").equals(mi.desc)) {
                return null;
            }
        }

        // Locate:
        //   aload 6; invokevirtual CakeType.isVanilla:()Z; ifne L_continue
        //   aload 6; ldc "double_cake"; invokevirtual CakeType.getBlockOfThis; invokestatic Utils.getID; astore 7
        LabelNode continueLabel = null;
        AbstractInsnNode astore7 = null;
        for (int i = 0; i + 7 < ops.size(); i++) {
            if (isVar(ops.get(i), Opcodes.ALOAD, 6)
                    && ops.get(i + 1) instanceof MethodInsnNode m1
                    && "isVanilla".equals(m1.name)
                    && "()Z".equals(m1.desc)
                    && ops.get(i + 2).getOpcode() == Opcodes.IFNE
                    && isVar(ops.get(i + 3), Opcodes.ALOAD, 6)
                    && ops.get(i + 4) instanceof LdcInsnNode ldc
                    && "double_cake".equals(ldc.cst)
                    && ops.get(i + 5) instanceof MethodInsnNode m2
                    && "getBlockOfThis".equals(m2.name)
                    && ops.get(i + 6) instanceof MethodInsnNode m3
                    && "net/mehvahdjukaar/moonlight/api/util/Utils".equals(m3.owner)
                    && "getID".equals(m3.name)
                    && isVar(ops.get(i + 7), Opcodes.ASTORE, 7)) {
                continueLabel = ((JumpInsnNode) ops.get(i + 2)).label;
                astore7 = ops.get(i + 7);
                break;
            }
        }
        if (continueLabel == null || astore7 == null) {
            throw new IllegalStateException("Could not locate dcId lookup in generateDoubleCakesAssets");
        }

        // if (sink.alreadyHasAssetAtLocation(manager, dcId, ResType.BLOCKSTATES)) continue;
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 7));
        guard.add(new FieldInsnNode(
            Opcodes.GETSTATIC,
            "net/mehvahdjukaar/moonlight/api/resources/ResType",
            "BLOCKSTATES",
            "Lnet/mehvahdjukaar/moonlight/api/resources/ResType;"));
        guard.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/mehvahdjukaar/moonlight/api/resources/pack/ResourceSink",
            "alreadyHasAssetAtLocation",
            "(Lnet/minecraft/server/packs/resources/ResourceManager;"
                + "Lnet/minecraft/resources/Identifier;"
                + "Lnet/mehvahdjukaar/moonlight/api/resources/ResType;)Z",
            false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, continueLabel));

        mn.instructions.insert(astore7, guard);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // --- Helpers ---

    private static List<AbstractInsnNode> realInsns(InsnList list) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) {
                out.add(n);
            }
        }
        return out;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean isVar(AbstractInsnNode n, int opcode, int var) {
        return n instanceof VarInsnNode v && v.getOpcode() == opcode && v.var == var;
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) {
            return false;
        }
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8).replace("\r\n", "\n");
        String[] sections = text.split("\n\n", -1);
        List<String> kept = new ArrayList<>();
        for (int i = 0; i < sections.length; i++) {
            String sec = sections[i];
            if (i == 0) {
                kept.add(sec.replaceAll("^\n+|\n+$", ""));
                continue;
            }
            String[] lines = sec.split("\n", -1);
            List<String> filtered = new ArrayList<>();
            boolean hasName = false;
            for (String ln : lines) {
                if (ln.isEmpty() || DIGEST_LINE.matcher(ln).matches()) {
                    continue;
                }
                if (ln.startsWith("Name:")) {
                    hasName = true;
                }
                filtered.add(ln);
            }
            if (hasName && filtered.size() > 1) {
                kept.add(String.join("\r\n", filtered));
            }
        }
        return (String.join("\r\n\r\n", kept) + "\r\n").getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] readEntry(ZipFile zf, ZipEntry ze) throws IOException {
        try (InputStream is = zf.getInputStream(ze);
             ByteArrayOutputStream baos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[16384];
            int r;
            while ((r = is.read(buf)) != -1) {
                baos.write(buf, 0, r);
            }
            return baos.toByteArray();
        }
    }

    private static void moveReplace(Path src, Path dst) throws IOException {
        try {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (AtomicMoveNotSupportedException ex) {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
        }
    }
}
"""


def find_asm_jars(explicit_dir: str | None) -> list[str]:
    candidates: list[Path] = []
    if explicit_dir:
        candidates.append(Path(explicit_dir))
    repo_root = Path(__file__).resolve().parents[2]
    candidates.append(repo_root / "_client" / "libraries" / "org" / "ow2" / "asm")
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    for base in candidates:
        if base.is_dir():
            jars = sorted(str(p) for p in base.rglob("*.jar"))
            if jars:
                return jars
    return []


def find_executable(name: str, fallbacks: list[Path]) -> str:
    found = shutil.which(name)
    if found:
        return found
    for cand in fallbacks:
        if cand.is_file():
            return str(cand)
    return name


def run_asm_tool(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    if not jars:
        return 0
    lib_jars = find_asm_jars(asm_dir)
    if not lib_jars:
        print("ERROR: OW2 ASM jars not found. Pass --asm-dir pointing to libraries/org/ow2/asm.", file=sys.stderr)
        return 2

    local_app_data = os.environ.get("LOCALAPPDATA", "")
    javac_bin = find_executable(
        "javac",
        [Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe")],
    )
    java_bin = find_executable(
        "java",
        [
            Path(local_app_data) / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / "java.exe",
            Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe"),
        ],
    )

    cp = os.pathsep.join(lib_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_dyn_") as tmp:
        src = Path(tmp) / "SwarmRun3DynpackPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        res = subprocess.run([javac_bin, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            if res.stdout:
                print(res.stdout, file=sys.stderr)
            if res.stderr:
                print(res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        cmd = [java_bin, "-cp", run_cp, "SwarmRun3DynpackPatcher", mode] + [str(j) for j in jars]
        return subprocess.run(cmd).returncode


def check_archives(jars: list[Path]) -> int:
    issues = 0
    for jp in jars:
        fname = jp.name
        with zipfile.ZipFile(jp, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                print(f"CORRUPT_ZIP_ENTRY: {fname} :: {bad}", file=sys.stderr)
                issues += 1
                continue
            for info in zf.infolist():
                if is_signature_entry(info.filename):
                    print(f"SIGNATURE_PRESENT: {fname} :: {info.filename}", file=sys.stderr)
                    issues += 1
                if info.filename.endswith(".jar"):
                    try:
                        with zipfile.ZipFile(io.BytesIO(zf.read(info.filename)), "r") as nzf:
                            nbad = nzf.testzip()
                            if nbad is not None:
                                print(f"CORRUPT_NESTED_JAR: {fname} :: {info.filename} :: {nbad}", file=sys.stderr)
                                issues += 1
                    except zipfile.BadZipFile as exc:
                        print(f"BAD_NESTED_JAR: {fname} :: {info.filename} -> {exc}", file=sys.stderr)
                        issues += 1
    return issues


def collect_target_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    res = cand.resolve()
                    if res not in seen:
                        seen.add(res)
                        jars.append(cand)
        elif p.is_file() and p.suffix.lower() == ".jar" and p.name in TARGET_SET:
            res = p.resolve()
            if res not in seen:
                seen.add(res)
                jars.append(p)
    return jars


def main() -> int:
    parser = argparse.ArgumentParser(description="Swarm Run 3 (MC 26.4) dynamic-pack patcher & verifier.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Target jar(s) or mods/ directory to patch in place.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Verify target jar(s) or mods/ directory.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    jars = collect_target_jars(args.apply if args.apply else args.check)
    if not jars:
        print("No target .jar files found.", file=sys.stderr)
        return 1

    if args.apply:
        rc = run_asm_tool("apply", jars, args.asm_dir)
        if rc != 0:
            return rc
        print(f"Run 3 dynpack --apply completed on {len(jars)} jar(s).")
        return 0

    rc_asm = run_asm_tool("check", jars, args.asm_dir)
    rc_zip = check_archives(jars)
    problems = (1 if rc_asm != 0 else 0) + rc_zip
    print(f"Checked {len(jars)} target jar(s): {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
