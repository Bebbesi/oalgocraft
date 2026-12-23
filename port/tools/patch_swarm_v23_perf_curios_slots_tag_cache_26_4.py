#!/usr/bin/env python3
"""
v23 World-Join Performance Optimization patcher for Curios-Suite-26.4.jar (MC 26.4).

Eliminates the #1 remaining Phase 4 (World Join) CPU hotspot measured in live `asus-rog`
AFTER JFR (`bench_boot_after.jfr`, `#2690`: `SessionSearchTrees.lambda$updateRecipes$1` =
**2,618 samples / 45.7% of ALL Phase 4 CPU on `Worker-Main-*`**):

- Root cause: During world join, `SessionSearchTrees.updateRecipes` builds tooltip search
  indices across ~75,000+ recipe result `ItemStack`s in parallel on `Worker-Main-*` threads.
  For every `ItemStack`, `CuriosSlots.getSlotTypes` evaluates every Curios slot (~20+ slots),
  hitting:
  1. `CuriosSlots.lambda$static$2` (`curios:tag` predicate), which allocates a new `Identifier`
     via `CuriosResources.resource(id)` (`Identifier.createUntrusted`) and calls `ItemTags.create`
     (`TagKey.create` -> Guava `Interner` lock) ~1.5M+ times per join!
  2. `CuriosSlots.PREDICATES`, wrapped in `Object2ObjectMaps.synchronize(new Object2ObjectArrayMap())`,
     creating a global mutex bottleneck across all `Worker-Main-*` threads.
- Fix (`top.theillusivec4.curios.impl.CuriosSlots`):
  1. Adds `private static final ConcurrentHashMap oalgo$TAG_CACHE` initialized in `<clinit>`.
  2. Replaces `Object2ObjectMaps.synchronize(new Object2ObjectArrayMap())` with
     `new ConcurrentHashMap()` for `PREDICATES` (lock-free concurrent reads).
  3. Caches `slotId -> TagKey<Item>` in `oalgo$TAG_CACHE` inside `lambda$static$2`, eliminating
     ~1.5M+ redundant `Identifier.createUntrusted` + `TagKey.create` calls and Guava interner
     contention per world join (and during Creative/JEI search and item hover tooltips).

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

TARGET_JAR = "Curios-Suite-26.4.jar"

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

public final class PatchCuriosSlotsTagCache {
    private static final long FIXED_ZIP_TIME = 315532800000L; // 1980-01-01 00:00:00 UTC

    private static final String TARGET_CLASS = "top/theillusivec4/curios/impl/CuriosSlots.class";
    private static final String OWNER = "top/theillusivec4/curios/impl/CuriosSlots";
    private static final String SLOT_CTX = "top/theillusivec4/curios/api/SlotContext";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String CURIOS_RES = "top/theillusivec4/curios/api/CuriosResources";
    private static final String CURIOS_TAGS = "top/theillusivec4/curios/api/CuriosTags";
    private static final String ITEM_TAGS = "net/minecraft/tags/ItemTags";
    private static final String TAG_KEY = "net/minecraft/tags/TagKey";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    private static final String MAP = "java/util/Map";
    private static final String STRING = "java/lang/String";
    private static final String OBJ = "java/lang/Object";
    private static final String CACHE_FIELD = "oalgo$TAG_CACHE";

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

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(check, 0);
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

    private static MethodNode findTagPredicateLambda(ClassNode cn) {
        String desc = "(L" + SLOT_CTX + ";L" + ITEM_STACK + ";)Z";
        for (MethodNode mn : cn.methods) {
            if (!mn.desc.equals(desc)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode min && min.owner.equals(ITEM_TAGS) && min.name.equals("create")) {
                    return mn;
                }
            }
        }
        return null;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static boolean hasFieldRef(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fin && fin.owner.equals(owner) && fin.name.equals(name)) {
                return true;
            }
        }
        return false;
    }

    private static byte[] patchCuriosSlots(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        MethodNode tagPred = findTagPredicateLambda(cn);
        if (clinit == null || tagPred == null) {
            throw new IllegalStateException("Missing expected CuriosSlots <clinit> or tag predicate lambda");
        }

        boolean alreadyPatched = hasField(cn, CACHE_FIELD)
                && hasFieldRef(tagPred, OWNER, CACHE_FIELD)
                && hasFieldRef(clinit, OWNER, CACHE_FIELD);
        if (alreadyPatched) {
            return null;
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: CuriosSlots tag cache");
        }

        if (!hasField(cn, CACHE_FIELD)) {
            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                    CACHE_FIELD, "L" + CHM + ";", null, null));
        }

        // 1. In <clinit>: replace Object2ObjectMaps.synchronize(new Object2ObjectArrayMap()) with new ConcurrentHashMap(),
        //    and initialize oalgo$TAG_CACHE = new ConcurrentHashMap()
        AbstractInsnNode putPred = null;
        for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fin
                    && fin.getOpcode() == Opcodes.PUTSTATIC
                    && fin.owner.equals(OWNER)
                    && fin.name.equals("PREDICATES")) {
                putPred = insn;
                break;
            }
        }
        if (putPred == null) {
            throw new IllegalStateException("Missing PUTSTATIC PREDICATES in CuriosSlots.<clinit>");
        }
        // Remove the preceding NEW Object2ObjectArrayMap / DUP / INVOKESPECIAL / INVOKESTATIC synchronize
        AbstractInsnNode cur = clinit.instructions.getFirst();
        while (cur != null && cur != putPred) {
            AbstractInsnNode next = cur.getNext();
            if (cur.getOpcode() >= 0) {
                clinit.instructions.remove(cur);
            }
            cur = next;
        }
        InsnList initMaps = new InsnList();
        initMaps.add(new TypeInsnNode(Opcodes.NEW, CHM));
        initMaps.add(new InsnNode(Opcodes.DUP));
        initMaps.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "()V", false));
        initMaps.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, CACHE_FIELD, "L" + CHM + ";"));
        initMaps.add(new TypeInsnNode(Opcodes.NEW, CHM));
        initMaps.add(new InsnNode(Opcodes.DUP));
        initMaps.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "()V", false));
        clinit.instructions.insertBefore(putPred, initMaps);

        // 2. Rewrite tagPred (SlotContext, ItemStack) -> boolean with lock-free ConcurrentHashMap cache
        // Locals:
        // 0: ctx (SlotContext)
        // 1: stack (ItemStack)
        // 2: id (String)
        // 3: tag (TagKey)
        // 4: prev (TagKey)
        InsnList il = new InsnList();
        LabelNode lHit = new LabelNode();
        LabelNode lCheckCurio = new LabelNode();
        LabelNode lTrue = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT_CTX, "identifier", "()L" + STRING + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, CACHE_FIELD, "L" + CHM + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, TAG_KEY));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHit));

        // Cache miss: compute once per slot identifier
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CURIOS_RES, "resource", "(L" + STRING + ";)L" + IDENTIFIER + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_TAGS, "create", "(L" + IDENTIFIER + ";)L" + TAG_KEY + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, CACHE_FIELD, "L" + CHM + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "putIfAbsent", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, TAG_KEY));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lHit));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(lHit);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{SLOT_CTX, ITEM_STACK, STRING, TAG_KEY}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "is", "(L" + TAG_KEY + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lTrue));

        il.add(lCheckCurio);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CURIOS_TAGS, "CURIO", "L" + TAG_KEY + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "is", "(L" + TAG_KEY + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lTrue);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{SLOT_CTX, ITEM_STACK, STRING, TAG_KEY}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        tagPred.instructions = il;
        tagPred.tryCatchBlocks = new ArrayList<>();
        tagPred.localVariables = null;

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
        Path tmp = Files.createTempFile(jarPath.getParent(), ".v23_curios_tag_", ".jar");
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
            System.err.println("Usage: PatchCuriosSlotsTagCache <check|apply> <jarPath>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path jarPath = Path.of(args[1]);

        byte[] raw;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze = zf.getEntry(TARGET_CLASS);
            if (ze == null) {
                System.err.println("ERROR: Missing " + TARGET_CLASS + " in " + jarPath);
                System.exit(2);
                return;
            }
            try (InputStream is = zf.getInputStream(ze)) {
                raw = readAll(is);
            }
        }

        byte[] patched;
        try {
            patched = patchCuriosSlots(raw, checkOnly);
        } catch (IllegalStateException ex) {
            System.err.println("ERROR [curios-slots-tag-cache]: " + ex.getMessage());
            System.exit(checkOnly && ex.getMessage() != null && ex.getMessage().startsWith("UNPATCHED:") ? 1 : 2);
            return;
        }

        if (patched == null) {
            System.out.println((checkOnly ? "OK (already patched): " : "NOOP (already patched): ") + jarPath.getFileName());
            return;
        }

        Map<String, byte[]> replacements = new HashMap<>();
        replacements.put(TARGET_CLASS, patched);
        rewriteJarDeterministic(jarPath, replacements);
        System.out.println("PATCHED: " + jarPath.getFileName() + " (" + TARGET_CLASS + ")");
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
        description="v23 world-join patcher: ConcurrentHashMap TagKey cache & lock-free PREDICATES in CuriosSlots."
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", metavar="PATH", help="Mods directory or Curios-Suite-26.4.jar to patch.")
    g.add_argument("--check", metavar="PATH", help="Mods directory or Curios-Suite-26.4.jar to verify.")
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

    with tempfile.TemporaryDirectory(prefix="v23_curios_tag_") as td:
        src = Path(td) / "PatchCuriosSlotsTagCache.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2
        r = subprocess.run([java, "-cp", td + os.pathsep + cp, "PatchCuriosSlotsTagCache", mode, str(jar_path)], capture_output=True)
        if r.stdout:
            sys.stdout.write(r.stdout.decode("utf-8", "replace"))
        if r.stderr:
            sys.stderr.write(r.stderr.decode("utf-8", "replace"))
        return r.returncode


if __name__ == "__main__":
    sys.exit(main())
