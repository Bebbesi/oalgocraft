#!/usr/bin/env python3
"""Swarm Phase 2t Productive Bees client entity-ID patcher (MC 26.4).

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.

Target jar:
  productivebees-26.4-13.13.0.jar (4 classes patched, 1 class added)

Crash (client, JEI page with bee ingredients):
  java.lang.IllegalStateException: Tried to access entity ID before ID assignment
    at net.minecraft.world.entity.Entity.getId(Entity.java:400)
    at net.minecraft.client.renderer.item.ItemModelResolver.updateForLiving(ItemModelResolver.java:34)
    at net.minecraft.client.renderer.entity.LivingEntityRenderer.extractRenderState(LivingEntityRenderer.java:297)
    ...
    at net.minecraft.client.renderer.entity.EntityRenderDispatcher.extractEntity(EntityRenderDispatcher.java:134)
    at cy.jdkdigital.productivebees.client.render.ingredient.BeeRenderer.render(BeeRenderer.java:38)

  In MC 26.4, `Entity.id` starts at `0` (unassigned) and `Entity.getId()` throws when `id == 0`.
  Productive Bees draws bees that are created with `EntityType.create(...)` but never added to a level
  (the `BeeIngredient.getCachedEntity` cache, bees inside jars and amber), so they never get an ID, and
  `LivingEntityRenderer.extractRenderState` reads it through `ItemModelResolver.updateForLiving`.

Fix:
  1. Adds `cy/jdkdigital/productivebees/client/render/ingredient/OalgoEntityIds` (generated with ASM):
     - `public static void ensureId(Entity)`: keeps any assigned ID; when `getId()` throws
       `IllegalStateException`, assigns a unique negative ID from a static `AtomicInteger` that starts at
       `-1073741824` and counts down. That range stays clear of `0` (unassigned), server IDs (positive),
       `-1` (vanilla `BaseSpawner`) and the `-2, -3, ...` range of `patch_swarm_p2g_pnc_26_4.py`. The
       entities are only drawn, never added to a level, so no ID lookup ever meets them.
     - `public static EntityRenderState extract(EntityRenderDispatcher, Entity, float)`:
       `ensureId(entity)` then `dispatcher.extractEntity(entity, partialTick)`.
  2. Redirects every `EntityRenderDispatcher.extractEntity(Entity, float)` call in the 4 classes that draw
     such bees to `OalgoEntityIds.extract` (same stack shape, so frames and max stack are unchanged):
     - `client/render/ingredient/BeeRenderer.render` (JEI ingredient list and bee recipe categories)
     - `client/render/item/JarBlockItemRenderer.extractArgument` (jar with a bee as an item)
     - `client/render/block/JarBlockEntityRenderer.extractRenderState` (placed jar with a bee)
     - `client/render/block/AmberBlockEntityRenderer.extractRenderState` (amber with an entity)

Keeps entry order, compression method and timestamps; the new class goes right after
`BeeRenderer.class` with that entry's timestamp. Validates every written class with
`CheckClassAdapter(..., true)`, verifies the full stream/CRC of the new jar before an
`8x500ms` atomic replace, and checks `testzip()`.

Usage:
    python port/tools/patch_swarm_p2t_pb_entity_ids_26_4.py --apply <mods_dir|jar> [--asm-dir <path>]
    python port/tools/patch_swarm_p2t_pb_entity_ids_26_4.py --check <mods_dir|jar> [--asm-dir <path>]

Environment: OALGO_JAVA_EXE / OALGO_JAVAC_EXE pick the JDK (17 or newer).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

TARGET_JAR = "productivebees-26.4-13.13.0.jar"

_CLIENT_DIR = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client"

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = tuple(
    c for c in (
        os.environ.get("OALGO_JAVA_EXE"),
        str(_CLIENT_DIR / "runtime" / "java-25" / "bin" / "java.exe"),
        r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin\java.exe",
        r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
    ) if c
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = tuple(
    c for c in (
        os.environ.get("OALGO_JAVAC_EXE"),
        r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin\javac.exe",
        r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
    ) if c
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (str(_CLIENT_DIR / "libraries" / "org" / "ow2" / "asm"),)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmP2tPbEntityIdsAsmPatcher {
    private static final int ASM_API = Opcodes.ASM9;
    private static final int DEFLATE_LEVEL = 6;

    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String DISPATCHER = "net/minecraft/client/renderer/entity/EntityRenderDispatcher";
    private static final String STATE = "net/minecraft/client/renderer/entity/state/EntityRenderState";
    private static final String EXTRACT_NAME = "extractEntity";
    private static final String EXTRACT_DESC = "(L" + ENTITY + ";F)L" + STATE + ";";

    private static final String HELPER = "cy/jdkdigital/productivebees/client/render/ingredient/OalgoEntityIds";
    private static final String HELPER_ENTRY = HELPER + ".class";
    private static final String HELPER_EXTRACT = "extract";
    private static final String HELPER_EXTRACT_DESC = "(L" + DISPATCHER + ";L" + ENTITY + ";F)L" + STATE + ";";
    private static final String HELPER_ENSURE = "ensureId";
    private static final String HELPER_ENSURE_DESC = "(L" + ENTITY + ";)V";
    private static final String ATOMIC = "java/util/concurrent/atomic/AtomicInteger";
    private static final String COUNTER = "NEXT_ID";
    private static final int FIRST_ID = -0x40000000;
    private static final String ISE = "java/lang/IllegalStateException";

    private static final String ANCHOR_ENTRY = "cy/jdkdigital/productivebees/client/render/ingredient/BeeRenderer.class";
    private static final String[] TARGETS = {
        "cy/jdkdigital/productivebees/client/render/ingredient/BeeRenderer",
        "cy/jdkdigital/productivebees/client/render/item/JarBlockItemRenderer",
        "cy/jdkdigital/productivebees/client/render/block/JarBlockEntityRenderer",
        "cy/jdkdigital/productivebees/client/render/block/AmberBlockEntityRenderer",
    };

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: SwarmP2tPbEntityIdsAsmPatcher <apply|check> <jar>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        int issues = processJar(Path.of(args[1]), apply);
        if (!apply && issues > 0) {
            System.exit(1);
        }
    }

    private static int processJar(Path jarPath, boolean apply) throws Exception {
        String fname = jarPath.getFileName().toString();
        Map<String, byte[]> originals = new LinkedHashMap<>();
        byte[] helperExisting = null;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String owner : TARGETS) {
                ZipEntry e = zf.getEntry(owner + ".class");
                if (e == null) throw new FileNotFoundException("Missing " + owner + ".class in " + fname);
                originals.put(owner + ".class", readAll(zf.getInputStream(e)));
            }
            ZipEntry h = zf.getEntry(HELPER_ENTRY);
            if (h != null) helperExisting = readAll(zf.getInputStream(h));
        }

        List<String> notes = new ArrayList<>();
        Map<String, byte[]> replacements = new LinkedHashMap<>();

        byte[] helper = buildHelper();
        validate(helper);
        if (helperExisting == null) {
            notes.add("HELPER_ADDED");
            replacements.put(HELPER_ENTRY, helper);
        } else if (!Arrays.equals(helperExisting, helper)) {
            notes.add("HELPER_UPDATED");
            replacements.put(HELPER_ENTRY, helper);
        }
        for (String owner : TARGETS) {
            byte[] patched = patchTarget(originals.get(owner + ".class"), owner, notes, apply);
            if (patched != null) replacements.put(owner + ".class", patched);
        }

        if (!apply) {
            for (String note : notes) {
                System.out.println("ASM_ISSUE: " + fname + " :: " + note);
            }
            return notes.size();
        }
        if (replacements.isEmpty()) {
            System.out.println("ASM already patched " + fname + " (0 changes)");
            return 0;
        }

        Path tmp = jarPath.resolveSibling(fname + ".swarmp2tpb.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
                zos.setLevel(DEFLATE_LEVEL);
                boolean hadSig = false;
                Enumeration<? extends ZipEntry> scan = zf.entries();
                while (scan.hasMoreElements()) {
                    if (isSignatureFile(scan.nextElement().getName())) {
                        hadSig = true;
                        break;
                    }
                }
                boolean helperWritten = false;
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    if (isSignatureFile(name)) continue;
                    if (HELPER_ENTRY.equals(name)) {
                        if (!helperWritten) {
                            writeEntry(zos, name, replacements.getOrDefault(name, helperExisting), in.getMethod(), in.getTime());
                            helperWritten = true;
                        }
                        continue;
                    }
                    byte[] data = replacements.containsKey(name) ? replacements.get(name) : readAll(zf.getInputStream(in));
                    if (hadSig && "META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    writeEntry(zos, name, data, in.getMethod(), in.getTime());
                    if (ANCHOR_ENTRY.equals(name) && !helperWritten && zf.getEntry(HELPER_ENTRY) == null) {
                        writeEntry(zos, HELPER_ENTRY, helper, ZipEntry.DEFLATED, in.getTime());
                        helperWritten = true;
                    }
                }
                if (!helperWritten) throw new IllegalStateException("Helper class was not written");
            }
            verifyZip(tmp);
            moveWithRetry(tmp, jarPath);
            System.out.println("ASM patched " + fname + " (" + replacements.size() + " entries: " + String.join(", ", notes) + ")");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return notes.size();
    }

    // --- Redirect EntityRenderDispatcher.extractEntity -> OalgoEntityIds.extract ---
    private static byte[] patchTarget(byte[] orig, String owner, List<String> notes, boolean apply) {
        ClassNode cn = new ClassNode(ASM_API);
        new ClassReader(orig).accept(cn, 0);
        if (!owner.equals(cn.name)) throw new IllegalStateException("Unexpected class name " + cn.name);
        int pending = 0;
        int done = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (!(insn instanceof MethodInsnNode mi)) continue;
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && DISPATCHER.equals(mi.owner)
                    && EXTRACT_NAME.equals(mi.name) && EXTRACT_DESC.equals(mi.desc)) {
                    pending++;
                    if (apply) {
                        mn.instructions.set(mi, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, HELPER, HELPER_EXTRACT, HELPER_EXTRACT_DESC, false));
                    }
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && HELPER.equals(mi.owner)
                    && HELPER_EXTRACT.equals(mi.name) && HELPER_EXTRACT_DESC.equals(mi.desc)) {
                    done++;
                }
            }
        }
        if (pending + done == 0) {
            throw new IllegalStateException("No extractEntity call in " + owner + " (jar changed?)");
        }
        if (pending == 0) return null;
        String simple = owner.substring(owner.lastIndexOf('/') + 1);
        notes.add(simple + "_EXTRACT_ENSURE_ID x" + pending);
        if (!apply) return null;
        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        validate(out);
        return out;
    }

    // --- Generated helper class ---
    private static byte[] buildHelper() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS | ClassWriter.COMPUTE_FRAMES) {
            @Override
            protected String getCommonSuperClass(String a, String b) {
                return "java/lang/Object";
            }
        };
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER | Opcodes.ACC_SYNTHETIC,
            HELPER, null, "java/lang/Object", null);
        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, COUNTER, "L" + ATOMIC + ";",
            null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        mv.visitCode();
        mv.visitTypeInsn(Opcodes.NEW, ATOMIC);
        mv.visitInsn(Opcodes.DUP);
        mv.visitLdcInsn(FIRST_ID);
        mv.visitMethodInsn(Opcodes.INVOKESPECIAL, ATOMIC, "<init>", "(I)V", false);
        mv.visitFieldInsn(Opcodes.PUTSTATIC, HELPER, COUNTER, "L" + ATOMIC + ";");
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // public static void ensureId(Entity e) {
        //     if (e == null) return;
        //     try { e.getId(); } catch (IllegalStateException unassigned) { e.setId(NEXT_ID.getAndDecrement()); }
        // }
        mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, HELPER_ENSURE, HELPER_ENSURE_DESC, null, null);
        mv.visitCode();
        Label tryStart = new Label();
        Label tryEnd = new Label();
        Label handler = new Label();
        Label notNull = new Label();
        mv.visitTryCatchBlock(tryStart, tryEnd, handler, ISE);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IFNONNULL, notNull);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitLabel(notNull);
        mv.visitLabel(tryStart);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getId", "()I", false);
        mv.visitInsn(Opcodes.POP);
        mv.visitLabel(tryEnd);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitLabel(handler);
        mv.visitInsn(Opcodes.POP);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETSTATIC, HELPER, COUNTER, "L" + ATOMIC + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ATOMIC, "getAndDecrement", "()I", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "setId", "(I)V", false);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // public static EntityRenderState extract(EntityRenderDispatcher d, Entity e, float partialTick) {
        //     ensureId(e);
        //     return d.extractEntity(e, partialTick);
        // }
        mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, HELPER_EXTRACT, HELPER_EXTRACT_DESC, null, null);
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, HELPER_ENSURE, HELPER_ENSURE_DESC, false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitVarInsn(Opcodes.FLOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DISPATCHER, EXTRACT_NAME, EXTRACT_DESC, false);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    // --- Helpers ---
    private static void validate(byte[] bytes) {
        new ClassReader(bytes).accept(new CheckClassAdapter(new ClassNode(ASM_API), true), 0);
    }

    private static void verifyZip(Path path) throws IOException {
        try (ZipFile zf = new ZipFile(path.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            byte[] buf = new byte[16384];
            while (en.hasMoreElements()) {
                try (InputStream is = zf.getInputStream(en.nextElement())) {
                    while (is.read(buf) >= 0) {
                        // verify stream + CRC
                    }
                }
            }
        }
    }

    private static void writeEntry(ZipOutputStream zos, String name, byte[] data, int origMethod, long time) throws IOException {
        ZipEntry out = new ZipEntry(name);
        if (time >= 0) {
            out.setTime(time);
        }
        if (origMethod == ZipEntry.STORED || name.endsWith("/")) {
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

    private static void moveWithRetry(Path src, Path dst) throws IOException, InterruptedException {
        IOException last = null;
        for (int attempt = 0; attempt < 8; attempt++) {
            try {
                try {
                    Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
                } catch (AtomicMoveNotSupportedException ignored) {
                    Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
                }
                return;
            } catch (IOException e) {
                last = e;
                Thread.sleep(500L);
            }
        }
        throw last;
    }

    private static boolean isSignatureFile(String name) {
        String up = name.toUpperCase(Locale.ROOT);
        if (!up.startsWith("META-INF/")) return false;
        return up.endsWith(".SF") || up.endsWith(".DSA") || up.endsWith(".RSA") || up.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8).replace("\r\n", "\n");
        String[] blocks = text.split("\n\n", -1);
        StringBuilder sb = new StringBuilder();
        boolean first = true;
        for (String block : blocks) {
            if (block.trim().isEmpty()) continue;
            if (!first) {
                boolean hasDigest = false;
                for (String line : block.split("\n")) {
                    if (line.contains("-Digest:") || line.contains("-Digest-Manifest")) {
                        hasDigest = true;
                        break;
                    }
                }
                if (hasDigest) continue;
                sb.append("\r\n");
            }
            for (String line : block.split("\n")) {
                if (first && line.contains("-Digest-Manifest")) continue;
                sb.append(line).append("\r\n");
            }
            first = false;
        }
        sb.append("\r\n");
        return sb.toString().getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = is.read(buf)) >= 0) {
            baos.write(buf, 0, n);
        }
        return baos.toByteArray();
    }
}
"""


def find_executable(name: str, candidates: tuple[str, ...]) -> str:
    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name} executable (set OALGO_{name.upper()}_EXE).")


def find_asm_jars(asm_dir: str | None) -> list[str]:
    roots: list[Path] = []
    if asm_dir:
        roots.append(Path(asm_dir))
    for cand in DEFAULT_ASM_ROOTS:
        p = Path(cand)
        if p.exists():
            roots.append(p)
    required = ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")
    for root in roots:
        if not root.is_dir():
            continue
        found: dict[str, Path] = {}
        for jar in sorted(root.rglob("asm*.jar")):
            base = jar.name.lower()
            for prefix in required:
                if base.startswith(prefix) and not base.endswith(("-sources.jar", "-javadoc.jar")):
                    found[prefix] = jar
        if all(k in found for k in required):
            return [str(p) for p in sorted(found.values())]
    raise FileNotFoundError(
        "Could not locate OW2 ASM 9.x jars (asm, asm-tree, asm-util, asm-analysis 9.x). Pass --asm-dir."
    )


def verify_zip_integrity(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"CORRUPT_ZIP: {jar_path.name} -> {bad}")


def run_asm_tool(mode: str, jar_path: Path, asm_dir: str | None) -> int:
    javac = find_executable("javac", DEFAULT_JAVAC_CANDIDATES)
    java = find_executable("java", DEFAULT_JAVA_CANDIDATES)
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_p2t_pb_") as td:
        td_path = Path(td)
        src = td_path / "SwarmP2tPbEntityIdsAsmPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE.lstrip(), encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "--release", "17", "-proc:none", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            text=True,
            check=False,
        )
        if comp.returncode != 0:
            print("javac failed:\n" + comp.stdout + comp.stderr, file=sys.stderr)
            return comp.returncode
        run_cp = os.pathsep.join([str(td_path), cp])
        proc = subprocess.run(
            [java, "-cp", run_cp, "SwarmP2tPbEntityIdsAsmPatcher", mode, str(jar_path)],
            check=False,
        )
        return proc.returncode


def resolve_target(target: str) -> Path:
    p = Path(target)
    if p.is_dir():
        return p / TARGET_JAR
    return p


def main() -> int:
    parser = argparse.ArgumentParser(description="Swarm Phase 2t Productive Bees client entity-ID patcher.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Mods directory (or Productive Bees jar) to patch.")
    group.add_argument("--check", metavar="MODS_DIR", help="Mods directory (or Productive Bees jar) to verify.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    mode = "apply" if args.apply else "check"
    jar_path = resolve_target(args.apply if args.apply else args.check)
    if not jar_path.is_file():
        print(f"MISSING_JAR: {jar_path}", file=sys.stderr)
        return 1

    t0 = time.monotonic()
    rc = run_asm_tool(mode, jar_path, args.asm_dir)
    if rc != 0:
        return rc
    verify_zip_integrity(jar_path)
    if mode == "check":
        dt = time.monotonic() - t0
        print(f"Checked {jar_path.name}: 0 problem(s) ({dt:.2f}s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
