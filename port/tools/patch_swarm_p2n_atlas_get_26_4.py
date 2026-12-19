#!/usr/bin/env python3
"""Swarm Phase 2n AtlasManager.get(SpriteId) atlas texture-ID ASM patcher (MC 26.4).

In MC 26.4, `AtlasManager.get(SpriteId)` (and `SpriteGetter.get(SpriteId)`) looks up
`SpriteId.atlasLocation()` in `AtlasManager.atlasByTexture` (keyed by texture sheet IDs
such as `TextureAtlas.LOCATION_BLOCKS = minecraft:textures/atlas/blocks.png` and
`Sheets.GUI_SHEET = minecraft:textures/atlas/gui.png`), NOT in `atlasById`
(`AtlasIds.BLOCKS = minecraft:blocks`, `AtlasIds.GUI = minecraft:gui`) and NOT the removed
1.21 `minecraft:textures/atlas/signs.png` atlas. A miss throws:
    IllegalArgumentException: Invalid atlas texture id: <id>

Complements `patch_swarm_p2c_atlas_id_26_4.py` (which fixes the inverse direction for
`AtlasManager.getAtlasOrThrow(Identifier)`); strictly disjoint jars and classes.

Full 324-jar + 136-JiJ (148,058-class) ASM SourceInterpreter dataflow audit confirmed
4 outer jars / 4 v69 classes / 7 `SpriteId` atlas-location bugs:

1. `arseng-2.1.1-beta.jar` (1 site — live crash in `MESourceJarBlockEntityRenderer`):
   - `gripe/_90/arseng/client/SourceRenderer.<clinit>()V`:
     `AtlasIds.BLOCKS` -> `TextureAtlas.LOCATION_BLOCKS` in `SOURCE_SPRITE = new SpriteId(...)`
     (`ars_nouveau:block/mana_still` is stitched on `blocks.png`).
2. `citadel-26.4-2.7.1.jar` (1 site — live crash when rendering effect-icon items):
   - `com/github/alexthe666/citadel/client/CitadelItemstackRenderer.submit(...)V`:
     `AtlasIds.GUI` -> `Sheets.GUI_SHEET` in `AtlasManager.get(new SpriteId(..., Hud.getMobEffectSprite(...)))`
     (`mob_effect/` sprites are stitched on `gui.png`).
3. `FarmersDelight-26.4-1.3.0.jar` (4 sites — `ModAtlases` canvas-sign `SpriteId`s):
   - `vectorwing/farmersdelight/common/registry/ModAtlases`:
     `AtlasIds.BLOCKS` -> `TextureAtlas.LOCATION_BLOCKS` in `createCanvasSignMaterial`,
     `createHangingCanvasSignMaterial`, `BLANK_CANVAS_SIGN_MATERIAL`, and
     `BLANK_HANGING_CANVAS_SIGN_MATERIAL`.
4. `amendments-26.1.2-3.1.1-neoforge.jar` (1 site — live crash on hanging signs adjacent to posts):
   - `net/mehvahdjukaar/amendments/AmendmentsClient.<clinit>()V`:
     `SIGN_SHEET` `"textures/atlas/signs.png"` -> `"textures/atlas/blocks.png"`, fixing both
     `CANVAS_SIGH_MATERIAL` and `HANGING_SIGN_EXTENSIONS` passed to `SpriteGetter.get(...)`
     in `HangingSignRendererExtension.submit(...)` (MC 26.4 removed `textures/atlas/signs.png`).

Preserves `ZipEntry.STORED` + exact CRC32 + size on existing `STORED` entries and directory
entries (including any nested `.jar` entries), uses explicit `DEFLATE` level 6 for compressed
entries, validates modified bytecode with `CheckClassAdapter(..., true)`, verifies full
stream/CRC and 0 duplicate entries before `8x500ms` atomic replace, and checks `testzip()`.

Usage:
    python port/tools/patch_swarm_p2n_atlas_get_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p2n_atlas_get_26_4.py --check <mods_dir> [--asm-dir <path>]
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

ARSENG_JAR = "arseng-2.1.1-beta.jar"
CITADEL_JAR = "citadel-26.4-2.7.1.jar"
FD_JAR = "FarmersDelight-26.4-1.3.0.jar"
AMENDMENTS_JAR = "amendments-26.1.2-3.1.1-neoforge.jar"

ALL_JARS: tuple[str, ...] = (
    ARSENG_JAR,
    CITADEL_JAR,
    FD_JAR,
    AMENDMENTS_JAR,
)

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = (
    str(
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        / "OalgoCraft"
        / "_client"
        / "runtime"
        / "java-25"
        / "bin"
        / "java.exe"
    ),
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        / "OalgoCraft"
        / "_client"
        / "libraries"
        / "org"
        / "ow2"
        / "asm"
    ),
)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmP2nAtlasGetAsmPatcher {
    private static final int ASM_API = Opcodes.ASM9;
    private static final int DEFLATE_LEVEL = 6;
    private static final int IO_BUF = 65536;

    private static final String ID = "net/minecraft/resources/Identifier";
    private static final String ID_DESC = "L" + ID + ";";
    private static final String SPRITE_ID = "net/minecraft/client/resources/model/sprite/SpriteId";
    private static final String SPRITE_ID_INIT_DESC = "(" + ID_DESC + ID_DESC + ")V";
    private static final String ATLAS_IDS = "net/minecraft/data/AtlasIds";
    private static final String TEX_ATLAS = "net/minecraft/client/renderer/texture/TextureAtlas";
    private static final String SHEETS = "net/minecraft/client/renderer/Sheets";

    private static final String ARSENG_JAR = "arseng-2.1.1-beta.jar";
    private static final String ARSENG_CLS = "gripe/_90/arseng/client/SourceRenderer";

    private static final String CITADEL_JAR = "citadel-26.4-2.7.1.jar";
    private static final String CITADEL_CLS = "com/github/alexthe666/citadel/client/CitadelItemstackRenderer";
    private static final String CITADEL_SUBMIT_DESC =
        "(Lnet/minecraft/world/item/ItemStack;Lcom/mojang/blaze3d/vertex/PoseStack;"
        + "Lnet/minecraft/client/renderer/SubmitNodeCollector;IIZI)V";

    private static final String FD_JAR = "FarmersDelight-26.4-1.3.0.jar";
    private static final String FD_CLS = "vectorwing/farmersdelight/common/registry/ModAtlases";
    private static final String FD_CREATE_DESC =
        "(Lnet/minecraft/world/item/DyeColor;)L" + SPRITE_ID + ";";

    private static final String AMEND_JAR = "amendments-26.1.2-3.1.1-neoforge.jar";
    private static final String AMEND_CLS = "net/mehvahdjukaar/amendments/AmendmentsClient";
    private static final String OLD_SIGNS_TEX = "textures/atlas/signs.png";
    private static final String NEW_BLOCKS_TEX = "textures/atlas/blocks.png";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: SwarmP2nAtlasGetAsmPatcher <apply|check> <mods_dir>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path modsDir = Path.of(args[1]);
        int issues = 0;
        issues += handleJar(modsDir.resolve(ARSENG_JAR), ARSENG_CLS + ".class", apply,
            SwarmP2nAtlasGetAsmPatcher::patchArseng);
        issues += handleJar(modsDir.resolve(CITADEL_JAR), CITADEL_CLS + ".class", apply,
            SwarmP2nAtlasGetAsmPatcher::patchCitadel);
        issues += handleJar(modsDir.resolve(FD_JAR), FD_CLS + ".class", apply,
            SwarmP2nAtlasGetAsmPatcher::patchFarmersDelight);
        issues += handleJar(modsDir.resolve(AMEND_JAR), AMEND_CLS + ".class", apply,
            SwarmP2nAtlasGetAsmPatcher::patchAmendments);
        if (!apply && issues > 0) {
            System.exit(1);
        }
    }

    @FunctionalInterface
    private interface ClassPatcher {
        byte[] patch(byte[] raw, List<String> notes, boolean apply) throws Exception;
    }

    private static int handleJar(Path jarPath, String entryName, boolean apply, ClassPatcher fn)
        throws Exception {
        String fname = jarPath.getFileName().toString();
        if (!Files.isRegularFile(jarPath)) {
            throw new FileNotFoundException("Missing jar: " + jarPath);
        }
        byte[] original;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze = zf.getEntry(entryName);
            if (ze == null) {
                throw new FileNotFoundException("Missing " + entryName + " in " + fname);
            }
            original = readAll(zf.getInputStream(ze));
        }
        List<String> notes = new ArrayList<>();
        byte[] updated = fn.patch(original, notes, apply);
        if (!apply) {
            if (notes.isEmpty()) {
                new ClassReader(original).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
                System.out.println("OK " + fname + " :: " + entryName);
            } else {
                for (String note : notes) {
                    System.out.println("ASM_ISSUE: " + fname + " :: " + note);
                }
            }
            return notes.size();
        }
        if (updated == null) {
            System.out.println("ALREADY_PATCHED " + fname + " :: " + entryName);
            return 0;
        }
        rewriteJarSingleEntry(jarPath, entryName, updated);
        System.out.println("PATCHED " + fname + " :: " + entryName + " (" + String.join("; ", notes) + ")");
        return 0;
    }

    // 1. arseng: SourceRenderer.<clinit> AtlasIds.BLOCKS -> TextureAtlas.LOCATION_BLOCKS
    private static byte[] patchArseng(byte[] raw, List<String> notes, boolean apply) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM_API);
        cr.accept(cn, 0);
        MethodNode mn = requireMethod(cn, "<clinit>", "()V");
        int changed = patchSpriteIdAtlasField(
            cn.name, mn, 1, ATLAS_IDS, "BLOCKS", TEX_ATLAS, "LOCATION_BLOCKS", notes, apply);
        if (changed == 0) return null;
        return emitClass(cr, cn);
    }

    // 2. citadel: CitadelItemstackRenderer.submit AtlasIds.GUI -> Sheets.GUI_SHEET
    private static byte[] patchCitadel(byte[] raw, List<String> notes, boolean apply) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM_API);
        cr.accept(cn, 0);
        MethodNode mn = requireMethod(cn, "submit", CITADEL_SUBMIT_DESC);
        int changed = patchSpriteIdAtlasField(
            cn.name, mn, 1, ATLAS_IDS, "GUI", SHEETS, "GUI_SHEET", notes, apply);
        if (changed == 0) return null;
        return emitClass(cr, cn);
    }

    // 3. FarmersDelight: ModAtlases (4 sites) AtlasIds.BLOCKS -> TextureAtlas.LOCATION_BLOCKS
    private static byte[] patchFarmersDelight(byte[] raw, List<String> notes, boolean apply)
        throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM_API);
        cr.accept(cn, 0);
        int changed = 0;
        changed += patchSpriteIdAtlasField(
            cn.name, requireMethod(cn, "createCanvasSignMaterial", FD_CREATE_DESC),
            1, ATLAS_IDS, "BLOCKS", TEX_ATLAS, "LOCATION_BLOCKS", notes, apply);
        changed += patchSpriteIdAtlasField(
            cn.name, requireMethod(cn, "createHangingCanvasSignMaterial", FD_CREATE_DESC),
            1, ATLAS_IDS, "BLOCKS", TEX_ATLAS, "LOCATION_BLOCKS", notes, apply);
        changed += patchSpriteIdAtlasField(
            cn.name, requireMethod(cn, "<clinit>", "()V"),
            2, ATLAS_IDS, "BLOCKS", TEX_ATLAS, "LOCATION_BLOCKS", notes, apply);
        if (changed == 0) return null;
        return emitClass(cr, cn);
    }

    // 4. amendments: AmendmentsClient.<clinit> SIGN_SHEET "textures/atlas/signs.png" -> "textures/atlas/blocks.png"
    private static byte[] patchAmendments(byte[] raw, List<String> notes, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM_API);
        cr.accept(cn, 0);
        MethodNode mn = requireMethod(cn, "<clinit>", "()V");
        List<AbstractInsnNode> real = realInsns(mn);
        LdcInsnNode targetLdc = null;
        boolean alreadyPatched = false;
        for (int i = 0; i + 2 < real.size(); i++) {
            AbstractInsnNode a = real.get(i);
            AbstractInsnNode b = real.get(i + 1);
            AbstractInsnNode c = real.get(i + 2);
            if (a instanceof LdcInsnNode ldc
                && b instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && ID.equals(mi.owner)
                && "withDefaultNamespace".equals(mi.name)
                && ("(Ljava/lang/String;)" + ID_DESC).equals(mi.desc)
                && c instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.PUTSTATIC
                && AMEND_CLS.equals(fi.owner)
                && "SIGN_SHEET".equals(fi.name)
                && ID_DESC.equals(fi.desc)) {
                if (NEW_BLOCKS_TEX.equals(ldc.cst)) {
                    alreadyPatched = true;
                } else if (OLD_SIGNS_TEX.equals(ldc.cst)) {
                    if (targetLdc != null) {
                        throw new IllegalStateException("Multiple SIGN_SHEET initializers in " + cn.name);
                    }
                    targetLdc = ldc;
                } else {
                    throw new IllegalStateException("Unexpected SIGN_SHEET literal: " + ldc.cst);
                }
            }
        }
        if (alreadyPatched && targetLdc == null) {
            return null;
        }
        if (targetLdc == null) {
            throw new IllegalStateException("Expected SIGN_SHEET initializer not found in " + cn.name);
        }
        notes.add("AmendmentsClient.SIGN_SHEET: \"" + OLD_SIGNS_TEX + "\" -> \"" + NEW_BLOCKS_TEX + "\"");
        if (!apply) {
            return null;
        }
        targetLdc.cst = NEW_BLOCKS_TEX;
        return emitClass(cr, cn);
    }

    /**
     * Uses ASM SourceInterpreter dataflow analysis to locate the exact GETSTATIC instruction
     * producing the 1st argument (atlasLocation) of each `new SpriteId(atlasLocation, texture)`
     * call in `mn`, verifying exact counts for both unpatched and patched states.
     */
    private static int patchSpriteIdAtlasField(
        String className,
        MethodNode mn,
        int expectedSites,
        String oldOwner,
        String oldField,
        String newOwner,
        String newField,
        List<String> notes,
        boolean apply
    ) throws Exception {
        Frame<SourceValue>[] frames = new Analyzer<>(new SourceInterpreter()).analyze(className, mn);
        AbstractInsnNode[] insns = mn.instructions.toArray();
        List<FieldInsnNode> toPatch = new ArrayList<>();
        int alreadyOk = 0;

        for (int i = 0; i < insns.length; i++) {
            if (!(insns[i] instanceof MethodInsnNode mi) || frames[i] == null) continue;
            if (mi.getOpcode() != Opcodes.INVOKESPECIAL
                || !SPRITE_ID.equals(mi.owner)
                || !"<init>".equals(mi.name)
                || !SPRITE_ID_INIT_DESC.equals(mi.desc)) {
                continue;
            }
            int ss = frames[i].getStackSize();
            if (ss < 3) {
                throw new IllegalStateException("Unexpected stack depth at SpriteId.<init> in " + className + "." + mn.name);
            }
            SourceValue atlasArg = frames[i].getStack(ss - 2);
            if (atlasArg.insns.size() != 1) {
                continue;
            }
            AbstractInsnNode prod = atlasArg.insns.iterator().next();
            if (!(prod instanceof FieldInsnNode fi) || fi.getOpcode() != Opcodes.GETSTATIC || !ID_DESC.equals(fi.desc)) {
                continue;
            }
            if (oldOwner.equals(fi.owner) && oldField.equals(fi.name)) {
                toPatch.add(fi);
            } else if (newOwner.equals(fi.owner) && newField.equals(fi.name)) {
                alreadyOk++;
            }
        }

        if (toPatch.isEmpty() && alreadyOk == expectedSites) {
            return 0;
        }
        if (toPatch.size() + alreadyOk != expectedSites || toPatch.isEmpty()) {
            throw new IllegalStateException(
                "Unexpected SpriteId atlas site count in " + className + "." + mn.name
                    + ": toPatch=" + toPatch.size() + ", alreadyOk=" + alreadyOk
                    + ", expected=" + expectedSites);
        }
        notes.add(mn.name + ": " + toPatch.size() + "x " + shortName(oldOwner) + "." + oldField
            + " -> " + shortName(newOwner) + "." + newField);
        if (!apply) {
            return 0;
        }
        for (FieldInsnNode fi : toPatch) {
            fi.owner = newOwner;
            fi.name = newField;
        }
        return toPatch.size();
    }

    private static String shortName(String internal) {
        int slash = internal.lastIndexOf('/');
        return slash >= 0 ? internal.substring(slash + 1) : internal;
    }

    private static byte[] emitClass(ClassReader cr, ClassNode cn) {
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        return out;
    }

    private static List<AbstractInsnNode> realInsns(MethodNode mn) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn.getOpcode() >= 0) out.add(insn);
        }
        return out;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("Method not found: " + cn.name + "." + name + desc);
    }

    private static void rewriteJarSingleEntry(Path jarPath, String targetEntry, byte[] newBytes)
        throws IOException, InterruptedException {
        String fname = jarPath.getFileName().toString();
        Path tmp = jarPath.resolveSibling(fname + ".swarmp2natlasget.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(
                     new BufferedOutputStream(Files.newOutputStream(tmp), IO_BUF))) {
                zos.setLevel(DEFLATE_LEVEL);
                boolean hadSig = false;
                Enumeration<? extends ZipEntry> scan = zf.entries();
                while (scan.hasMoreElements()) {
                    if (isSignatureFile(scan.nextElement().getName())) {
                        hadSig = true;
                        break;
                    }
                }
                Set<String> seen = new HashSet<>();
                byte[] copyBuf = new byte[IO_BUF];
                boolean replaced = false;
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    if (!seen.add(name)) {
                        throw new IOException("Duplicate ZIP entry in " + fname + ": " + name);
                    }
                    if (isSignatureFile(name)) {
                        continue;
                    }
                    if (targetEntry.equals(name)) {
                        writeEntryBytes(zos, name, newBytes, in.getMethod(), in.getTime());
                        replaced = true;
                    } else if (hadSig && "META-INF/MANIFEST.MF".equals(name)) {
                        byte[] stripped = stripManifestDigests(readAll(zf.getInputStream(in)));
                        writeEntryBytes(zos, name, stripped, in.getMethod(), in.getTime());
                    } else if (in.getMethod() == ZipEntry.STORED || name.endsWith("/")) {
                        byte[] data = name.endsWith("/") ? new byte[0] : readAll(zf.getInputStream(in));
                        writeEntryBytes(zos, name, data, ZipEntry.STORED, in.getTime());
                    } else {
                        ZipEntry out = new ZipEntry(name);
                        if (in.getTime() >= 0) out.setTime(in.getTime());
                        out.setMethod(ZipEntry.DEFLATED);
                        zos.putNextEntry(out);
                        try (InputStream is = zf.getInputStream(in)) {
                            int n;
                            while ((n = is.read(copyBuf)) >= 0) {
                                zos.write(copyBuf, 0, n);
                            }
                        }
                        zos.closeEntry();
                    }
                }
                if (!replaced) {
                    throw new IOException("Target entry not written: " + targetEntry);
                }
            }
            verifyZip(tmp);
            moveWithRetry(tmp, jarPath);
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    private static void verifyZip(Path path) throws IOException {
        Set<String> seen = new HashSet<>();
        byte[] buf = new byte[IO_BUF];
        try (ZipFile zf = new ZipFile(path.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                if (!seen.add(ze.getName())) {
                    throw new IOException("Duplicate ZIP entry after rewrite: " + ze.getName());
                }
                try (InputStream is = zf.getInputStream(ze)) {
                    while (is.read(buf) >= 0) {
                        // full stream + CRC verification
                    }
                }
            }
        }
    }

    private static void writeEntryBytes(ZipOutputStream zos, String name, byte[] data, int origMethod, long time)
        throws IOException {
        ZipEntry out = new ZipEntry(name);
        if (time >= 0) out.setTime(time);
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
        if (data.length > 0) zos.write(data);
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
        byte[] buf = new byte[IO_BUF];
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
    raise FileNotFoundError(f"Could not locate {name} executable.")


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
        names = [info.filename for info in zf.infolist()]
        if len(names) != len(set(names)):
            seen: set[str] = set()
            dups = [n for n in names if n in seen or seen.add(n)]
            raise RuntimeError(f"DUPLICATE_ZIP_ENTRIES: {jar_path.name} -> {dups[:5]}")
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"CORRUPT_ZIP: {jar_path.name} -> {bad}")


def run_asm_tool(mode: str, mods_dir: Path, asm_dir: str | None) -> int:
    javac = find_executable("javac", DEFAULT_JAVAC_CANDIDATES)
    java = find_executable("java", DEFAULT_JAVA_CANDIDATES)
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_p2n_atlas_get_") as td:
        td_path = Path(td)
        src = td_path / "SwarmP2nAtlasGetAsmPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE.lstrip(), encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "--release", "21", "-proc:none", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            check=False,
        )
        if comp.returncode != 0:
            err = (comp.stdout + comp.stderr).decode("utf-8", errors="replace")
            print("javac failed:\n" + err, file=sys.stderr)
            return comp.returncode
        run_cp = os.pathsep.join([str(td_path), cp])
        proc = subprocess.run(
            [java, "-cp", run_cp, "SwarmP2nAtlasGetAsmPatcher", mode, str(mods_dir)],
            check=False,
        )
        return proc.returncode


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Swarm Phase 2n AtlasManager.get(SpriteId) atlas texture-ID patcher (MC 26.4)."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Mods directory to patch.")
    group.add_argument("--check", metavar="MODS_DIR", help="Mods directory to verify.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    mode = "apply" if args.apply else "check"
    mods_dir = Path(args.apply if args.apply else args.check)
    if not mods_dir.is_dir():
        print(f"MISSING_MODS_DIR: {mods_dir}", file=sys.stderr)
        return 1
    for jar_name in ALL_JARS:
        jp = mods_dir / jar_name
        if not jp.is_file():
            print(f"MISSING_JAR: {jp}", file=sys.stderr)
            return 1

    t0 = time.monotonic()
    rc = run_asm_tool(mode, mods_dir, args.asm_dir)
    if rc != 0:
        return rc

    if mode == "check":
        for jar_name in ALL_JARS:
            verify_zip_integrity(mods_dir / jar_name)
        dt = time.monotonic() - t0
        print(f"Checked {len(ALL_JARS)} jars: 0 problem(s) ({dt:.2f}s).")
    else:
        dt = time.monotonic() - t0
        print(f"Apply complete across {len(ALL_JARS)} jars ({dt:.2f}s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
