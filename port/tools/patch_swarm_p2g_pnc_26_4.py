#!/usr/bin/env python3
"""Swarm Phase 2g PneumaticCraft: Repressurized crash patcher (MC 26.4).

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.

Target jar:
  pneumaticcraft-repressurized-8.2.25+mc26.4.jar (2 classes, both classfile v69)

Fixes:
1. `me/desht/pneumaticcraft/common/block/entity/utility/PneumaticDoorBlockEntity`:
   - `<init>(BlockPos, BlockState)` left `private DyeColor color` uninitialized (`null`),
     while `getColor()` already returns `Objects.requireNonNullElse(color, DyeColor.WHITE)`,
     `applyImplicitComponents` defaults to `DyeColor.WHITE`, and `loadAdditional` defaults to
     `DyeColor.byId(0)` (`WHITE`). `saveAdditional` called `this.color.getId()` directly
     (NPE on chunk save when placed via `setBlock`/schematic/etc.) and `collectImplicitComponents`
     read `this.color` directly.
   - Initializes `this.color = DyeColor.WHITE` before `return` in `<init>`, and routes both
     `saveAdditional` and `collectImplicitComponents` through `this.getColor()` (also protects
     against `setColorRaw(null)`).
   - Sole `saveAdditional` + `DyeColor` class in the jar.

2. `me/desht/pneumaticcraft/client/util/ClientUtils`:
   - In MC 26.4, `Entity.id` starts at `0` (unassigned) and `Entity.getId()` throws
     `IllegalStateException("Tried to access entity ID before ID assignment")` when `id == 0`.
     `ClientUtils.spawnEntityClientside(Entity)` called `((ClientLevel) getClientLevel()).addEntity(entity)`
     directly on freshly constructed client-only entities (`ProgrammableControllerEntity` and
     `RingEntity` from `PacketSpawnRing`), crashing in `ClientLevel.addEntity:552`.
   - Adds `private static final AtomicInteger oalgo$NEXT_CLIENT_ID = new AtomicInteger(-2)`
     (skipping `0` unassigned, `1..` positive server IDs, and `-1` used by vanilla `BaseSpawner`)
     and `private static synthetic void oalgo$ensureEntityId(Entity)` invoked at the start of
     `spawnEntityClientside(Entity)` before `EntityJoinLevelEvent` / `ClientLevel.addEntity`.
     Preserves any already-assigned non-zero ID; assigns a unique decrementing negative ID
     (wrapping cleanly across `Integer.MIN_VALUE` back to `-2`) when `getId()` throws
     `IllegalStateException`, so multiple client-only entities do not discard each other.
   - Sole `ClientLevel.addEntity` caller in the jar (fixes both callers:
     `ProgrammableControllerBlockEntity.tickClient` and `PacketSpawnRing`).

Preserves `ZipEntry.STORED` + CRC32 + size on existing `STORED` entries/dirs, uses
explicit `DEFLATE` level 6 for compressed entries, validates modified bytecode with
`CheckClassAdapter(..., true)`, verifies full stream/CRC before `8x500ms` atomic
replace, and checks `testzip()`.

Usage:
    python port/tools/patch_swarm_p2g_pnc_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p2g_pnc_26_4.py --check <mods_dir> [--asm-dir <path>]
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

TARGET_JAR = "pneumaticcraft-repressurized-8.2.25+mc26.4.jar"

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
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmP2gPncAsmPatcher {
    private static final int ASM_API = Opcodes.ASM9;
    private static final int DEFLATE_LEVEL = 6;

    // 1. PneumaticDoorBlockEntity
    private static final String DOOR_BE = "me/desht/pneumaticcraft/common/block/entity/utility/PneumaticDoorBlockEntity";
    private static final String DOOR_BE_ENTRY = DOOR_BE + ".class";
    private static final String DYE_COLOR = "net/minecraft/world/item/DyeColor";
    private static final String DYE_DESC = "L" + DYE_COLOR + ";";
    private static final String DOOR_CTOR_DESC =
        "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V";
    private static final String SAVE_DESC = "(Lnet/minecraft/world/level/storage/ValueOutput;)V";
    private static final String COLLECT_DESC = "(Lnet/minecraft/core/component/DataComponentMap$Builder;)V";

    // 2. ClientUtils
    private static final String CLIENT_UTILS = "me/desht/pneumaticcraft/client/util/ClientUtils";
    private static final String CLIENT_UTILS_ENTRY = CLIENT_UTILS + ".class";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String ENTITY_DESC = "L" + ENTITY + ";";
    private static final String ATOMIC_INT = "java/util/concurrent/atomic/AtomicInteger";
    private static final String ATOMIC_INT_DESC = "L" + ATOMIC_INT + ";";
    private static final String COUNTER_FIELD = "oalgo$NEXT_CLIENT_ID";
    private static final String ENSURE_METHOD = "oalgo$ensureEntityId";
    private static final String ENSURE_DESC = "(" + ENTITY_DESC + ")V";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: SwarmP2gPncAsmPatcher <apply|check> <jar>");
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
        byte[] doorOrig;
        byte[] cuOrig;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry eDoor = zf.getEntry(DOOR_BE_ENTRY);
            ZipEntry eCu = zf.getEntry(CLIENT_UTILS_ENTRY);
            if (eDoor == null) throw new FileNotFoundException("Missing " + DOOR_BE_ENTRY);
            if (eCu == null) throw new FileNotFoundException("Missing " + CLIENT_UTILS_ENTRY);
            doorOrig = readAll(zf.getInputStream(eDoor));
            cuOrig = readAll(zf.getInputStream(eCu));
        }

        List<String> notes = new ArrayList<>();
        Map<String, byte[]> replacements = new LinkedHashMap<>();

        byte[] doorPatched = patchDoorBe(doorOrig, notes, apply);
        if (doorPatched != null) {
            replacements.put(DOOR_BE_ENTRY, doorPatched);
        }
        byte[] cuPatched = patchClientUtils(cuOrig, notes, apply);
        if (cuPatched != null) {
            replacements.put(CLIENT_UTILS_ENTRY, cuPatched);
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

        Path tmp = jarPath.resolveSibling(fname + ".swarmp2gpnc.tmp");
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
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    if (isSignatureFile(name)) {
                        continue;
                    }
                    byte[] data = replacements.containsKey(name) ? replacements.get(name) : readAll(zf.getInputStream(in));
                    if (hadSig && "META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    writeEntry(zos, name, data, in.getMethod(), in.getTime());
                }
            }
            verifyZip(tmp);
            moveWithRetry(tmp, jarPath);
            System.out.println("ASM patched " + fname + " (" + replacements.size() + " classes: " + String.join(", ", notes) + ")");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return notes.size();
    }

    // --- Fix 1: PneumaticDoorBlockEntity ---
    private static byte[] patchDoorBe(byte[] orig, List<String> notes, boolean apply) {
        ClassNode cn = new ClassNode(ASM_API);
        new ClassReader(orig).accept(cn, 0);
        boolean changed = false;

        // 1a. <init>: initialize this.color = DyeColor.WHITE
        MethodNode ctor = requireMethod(cn, "<init>", DOOR_CTOR_DESC);
        if (!putsField(ctor, DOOR_BE, "color", DYE_DESC)) {
            notes.add("DOOR_BE_INIT_COLOR_WHITE");
            if (apply) {
                InsnList init = new InsnList();
                init.add(new VarInsnNode(Opcodes.ALOAD, 0));
                init.add(new FieldInsnNode(Opcodes.GETSTATIC, DYE_COLOR, "WHITE", DYE_DESC));
                init.add(new FieldInsnNode(Opcodes.PUTFIELD, DOOR_BE, "color", DYE_DESC));
                AbstractInsnNode ret = findReturn(ctor);
                ctor.instructions.insertBefore(ret, init);
                changed = true;
            }
        }

        // 1b. saveAdditional: getfield color -> invokevirtual getColor()
        MethodNode save = requireMethod(cn, "saveAdditional", SAVE_DESC);
        if (replaceColorGetField(save, false)) {
            notes.add("DOOR_BE_SAVE_GETCOLOR");
            if (apply) {
                replaceColorGetField(save, true);
                changed = true;
            }
        } else if (!callsMethod(save, DOOR_BE, "getColor", "()" + DYE_DESC)) {
            throw new IllegalStateException("Neither getfield color nor getColor() in " + DOOR_BE + ".saveAdditional");
        }

        // 1c. collectImplicitComponents: getfield color -> invokevirtual getColor()
        MethodNode collect = requireMethod(cn, "collectImplicitComponents", COLLECT_DESC);
        if (replaceColorGetField(collect, false)) {
            notes.add("DOOR_BE_COLLECT_GETCOLOR");
            if (apply) {
                replaceColorGetField(collect, true);
                changed = true;
            }
        } else if (!callsMethod(collect, DOOR_BE, "getColor", "()" + DYE_DESC)) {
            throw new IllegalStateException("Neither getfield color nor getColor() in " + DOOR_BE + ".collectImplicitComponents");
        }

        if (!changed) {
            return null;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        return cw.toByteArray();
    }

    private static boolean replaceColorGetField(MethodNode m, boolean apply) {
        int hits = 0;
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETFIELD
                && DOOR_BE.equals(fi.owner)
                && "color".equals(fi.name)
                && DYE_DESC.equals(fi.desc)) {
                hits++;
                if (apply) {
                    m.instructions.set(fi, new MethodInsnNode(
                        Opcodes.INVOKEVIRTUAL, DOOR_BE, "getColor", "()" + DYE_DESC, false
                    ));
                }
            }
        }
        return hits > 0;
    }

    // --- Fix 2: ClientUtils ---
    private static byte[] patchClientUtils(byte[] orig, List<String> notes, boolean apply) {
        ClassNode cn = new ClassNode(ASM_API);
        new ClassReader(orig).accept(cn, 0);
        boolean changed = false;

        // 2a. static field oalgo$NEXT_CLIENT_ID
        if (!hasField(cn, COUNTER_FIELD, ATOMIC_INT_DESC)) {
            notes.add("CLIENT_UTILS_ADD_COUNTER_FIELD");
            if (apply) {
                cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                    COUNTER_FIELD,
                    ATOMIC_INT_DESC,
                    null,
                    null
                ));
                changed = true;
            }
        }

        // 2b. <clinit> initializing oalgo$NEXT_CLIENT_ID = new AtomicInteger(-2)
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null || !putsStaticField(clinit, CLIENT_UTILS, COUNTER_FIELD, ATOMIC_INT_DESC)) {
            notes.add("CLIENT_UTILS_INIT_COUNTER");
            if (apply) {
                InsnList init = new InsnList();
                init.add(new TypeInsnNode(Opcodes.NEW, ATOMIC_INT));
                init.add(new InsnNode(Opcodes.DUP));
                init.add(new IntInsnNode(Opcodes.BIPUSH, -2));
                init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ATOMIC_INT, "<init>", "(I)V", false));
                init.add(new FieldInsnNode(Opcodes.PUTSTATIC, CLIENT_UTILS, COUNTER_FIELD, ATOMIC_INT_DESC));
                if (clinit == null) {
                    clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
                    clinit.instructions.add(init);
                    clinit.instructions.add(new InsnNode(Opcodes.RETURN));
                    clinit.maxStack = 0;
                    clinit.maxLocals = 0;
                    cn.methods.add(clinit);
                } else {
                    clinit.instructions.insertBefore(findReturn(clinit), init);
                }
                changed = true;
            }
        }

        // 2c. helper oalgo$ensureEntityId(Entity)
        MethodNode helper = findMethod(cn, ENSURE_METHOD, ENSURE_DESC);
        if (helper == null || !callsMethod(helper, ENTITY, "setId", "(I)V")
            || !callsMethod(helper, ATOMIC_INT, "getAndDecrement", "()I")) {
            notes.add("CLIENT_UTILS_ENSURE_ENTITY_ID");
            if (apply) {
                if (helper != null) {
                    cn.methods.remove(helper);
                }
                cn.methods.add(createEnsureEntityId());
                changed = true;
            }
        }

        // 2d. spawnEntityClientside(Entity): call oalgo$ensureEntityId(entity) before addEntity
        MethodNode spawn = requireMethod(cn, "spawnEntityClientside", ENSURE_DESC);
        if (!callsMethod(spawn, CLIENT_UTILS, ENSURE_METHOD, ENSURE_DESC)) {
            if (!callsMethod(spawn, "net/minecraft/client/multiplayer/ClientLevel", "addEntity", ENSURE_DESC)) {
                throw new IllegalStateException("Unexpected ClientUtils.spawnEntityClientside body.");
            }
            notes.add("CLIENT_UTILS_HOOK_SPAWN");
            if (apply) {
                InsnList pre = new InsnList();
                pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
                pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLIENT_UTILS, ENSURE_METHOD, ENSURE_DESC, false));
                spawn.instructions.insert(pre);
                changed = true;
            }
        }

        if (!changed) {
            return null;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        return cw.toByteArray();
    }

    private static MethodNode createEnsureEntityId() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            ENSURE_METHOD,
            ENSURE_DESC,
            null,
            null
        );
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();
        LabelNode doSet = new LabelNode();
        LabelNode ret = new LabelNode();

        m.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, "java/lang/IllegalStateException"));

        // if (entity == null) return;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, ret));

        // try { entity.getId(); return; }
        m.instructions.add(tryStart);
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getId", "()I", false));
        m.instructions.add(new InsnNode(Opcodes.POP));
        m.instructions.add(tryEnd);
        m.instructions.add(new JumpInsnNode(Opcodes.GOTO, ret));

        // catch (IllegalStateException ignored) { ... }
        m.instructions.add(catchHandler);
        m.instructions.add(new FrameNode(
            Opcodes.F_FULL,
            1,
            new Object[] {ENTITY},
            1,
            new Object[] {"java/lang/IllegalStateException"}
        ));
        m.instructions.add(new InsnNode(Opcodes.POP));

        // int id = oalgo$NEXT_CLIENT_ID.getAndDecrement();
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, CLIENT_UTILS, COUNTER_FIELD, ATOMIC_INT_DESC));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_INT, "getAndDecrement", "()I", false));
        m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));

        // if (id >= -1) { oalgo$NEXT_CLIENT_ID.compareAndSet(id - 1, -2); id = -2; }
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        m.instructions.add(new InsnNode(Opcodes.ICONST_M1));
        m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, doSet));
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, CLIENT_UTILS, COUNTER_FIELD, ATOMIC_INT_DESC));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.ISUB));
        m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, -2));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_INT, "compareAndSet", "(II)Z", false));
        m.instructions.add(new InsnNode(Opcodes.POP));
        m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, -2));
        m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));

        // entity.setId(id);
        m.instructions.add(doSet);
        m.instructions.add(new FrameNode(
            Opcodes.F_FULL,
            2,
            new Object[] {ENTITY, Opcodes.INTEGER},
            0,
            new Object[0]
        ));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "setId", "(I)V", false));

        m.instructions.add(ret);
        m.instructions.add(new FrameNode(
            Opcodes.F_FULL,
            1,
            new Object[] {ENTITY},
            0,
            new Object[0]
        ));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        m.maxStack = 0;
        m.maxLocals = 2;
        return m;
    }

    // --- Helpers ---
    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) return true;
        }
        return false;
    }

    private static boolean putsField(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                && owner.equals(fi.owner) && name.equals(fi.name) && desc.equals(fi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean putsStaticField(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC
                && owner.equals(fi.owner) && name.equals(fi.name) && desc.equals(fi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean callsMethod(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && owner.equals(mi.owner) && name.equals(mi.name) && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode findReturn(MethodNode mn) {
        AbstractInsnNode found = null;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn.getOpcode() == Opcodes.RETURN) {
                found = insn;
            }
        }
        if (found == null) throw new IllegalStateException("No RETURN in " + mn.name + mn.desc);
        return found;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode m = findMethod(cn, name, desc);
        if (m == null) throw new IllegalStateException("Method not found: " + cn.name + "." + name + desc);
        return m;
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
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"CORRUPT_ZIP: {jar_path.name} -> {bad}")


def run_asm_tool(mode: str, jar_path: Path, asm_dir: str | None) -> int:
    javac = find_executable("javac", DEFAULT_JAVAC_CANDIDATES)
    java = find_executable("java", DEFAULT_JAVA_CANDIDATES)
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_p2g_pnc_") as td:
        td_path = Path(td)
        src = td_path / "SwarmP2gPncAsmPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE.lstrip(), encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "--release", "21", "-proc:none", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            text=True,
            check=False,
        )
        if comp.returncode != 0:
            print("javac failed:\n" + comp.stdout + comp.stderr, file=sys.stderr)
            return comp.returncode
        run_cp = os.pathsep.join([str(td_path), cp])
        proc = subprocess.run(
            [java, "-cp", run_cp, "SwarmP2gPncAsmPatcher", mode, str(jar_path)],
            check=False,
        )
        return proc.returncode


def resolve_target(target: str) -> Path:
    p = Path(target)
    if p.is_dir():
        return p / TARGET_JAR
    return p


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Swarm Phase 2g PneumaticCraft crash patcher."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Mods directory (or PneumaticCraft jar) to patch.")
    group.add_argument("--check", metavar="MODS_DIR", help="Mods directory (or PneumaticCraft jar) to verify.")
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
    if mode == "check":
        verify_zip_integrity(jar_path)
        dt = time.monotonic() - t0
        print(f"Checked {jar_path.name}: 0 problem(s) ({dt:.2f}s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
