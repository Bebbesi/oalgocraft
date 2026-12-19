#!/usr/bin/env python3
"""Swarm Phase 2i-1 Goety crash & spawn-data patcher (MC 26.4).

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.

Target jar:
  goety-3.2.3.jar (5 classes, all classfile v69; 0 nested jars)

Fixes (from Run B8 crash/failures + full 3,610-class Goety scans):
1. `com/Polarice3/Goety/client/render/PrisonerRenderer`:
   - `shouldRender(Prisoner, Frustum, double, double, double)` called
     `invokespecial GoetyMobRenderer.shouldRender(Mob, Frustum, double, double, double, float)`
     with `0.0f`, which in Goety's MC 26.4 shim delegates virtually back to the 5-arg
     `shouldRender(Mob, Frustum, double, double, double)` -> `PrisonerRenderer`'s synthetic
     bridge -> infinite 3-frame `StackOverflowError` on the render thread.
   - Removes `fconst_0` and redirects `invokespecial` to the 5-arg
     `GoetyMobRenderer.shouldRender(Mob, Frustum, double, double, double)` (matching sibling
     `GuardianServantRenderer.shouldRender` 1:1, which calls `super` 5-arg -> `MobRenderer`
     6-arg). Full 3,610-class super->virtual overload-cycle scan confirmed this is the sole
     hit in `goety-3.2.3.jar`.
   - Leaves texture constants (patched by `patch_swarm_run15_mobs_26_4.py`) untouched.
2. `com/Polarice3/Goety/utils/MobUtil`, `com/Polarice3/Goety/common/entities/neutral/Owned`,
   `com/Polarice3/Goety/common/entities/ally/spider/AbstractSpiderServant`:
   - In MC 26.4, `Entity.isAlliedTo(Entity)` is symmetric
     (`this == other || this.considersEntityAsAlly(other) || other.considersEntityAsAlly(this)`).
   - `MobUtil.illagerAllies(a, b)` (called by 8 `considersEntityAsAlly` overrides, including
     `HuntingIllagerEntity`, `Vizier`, `VizierClone`, `Irk`, `Ripper`, `SquallGolem`,
     `HostileRedstoneGolem`, `HostileRedstoneMonstrosity`; 0 direct callers) ended the unowned
     non-hostile `IOwned` illager branch with `return b.isAlliedTo(a)`, which bounced right
     back into `a.considersEntityAsAlly(b)` -> `MobUtil.illagerAllies(a, b)` -> infinite
     `StackOverflowError` across all 8 illager servants (`crusher_servant`, `cryologer_servant`,
     `enchanter_servant`, `evoker_servant`, `mountaineer_servant`, `neollager`,
     `pillager_servant`, `royal_guard_servant`).
   - Replaces that recursive `b.isAlliedTo(a)` call with `false` (`Entity.isAlliedTo` already
     evaluates `b.considersEntityAsAlly(a)` on its symmetric branch, preserving `isAllyWith`
     semantics identically in both directions).
   - Adds `private static final ThreadLocal<IdentityHashMap<Entity, Boolean>> oalgo$ALLY_GUARD`
     and `public static synthetic boolean oalgo$guardedIsAlliedTo(Entity, Entity, Entity)` on
     `MobUtil` (using `try/finally` cleanup), and routes the 4 owner-forwarding
     `isAlliedTo(Entity)` calls in `MobUtil.illagerAllies` (`Vex`, `Irk`, `Tormentor`,
     owned `IOwned`) plus both owner `isAlliedTo(Entity)` calls in
     `Owned.considersEntityAsAlly` and `AbstractSpiderServant.considersEntityAsAlly` through
     it to prevent recursion on self-owned or cyclic owner chains.
3. `com/Polarice3/Goety/common/entities/projectiles/AbstractBeam` (sole subclass
   `CorruptedBeam`; only other `IEntityWithComplexSpawn` class in Goety is `SeatEntity`,
   whose `writeSpawnData`/`readSpawnData` are both empty no-ops):
   - `writeSpawnData` omitted `ownerUUID` when `null` (writing only the 1-byte `itemBase`
     boolean), while `readSpawnData` unconditionally called `buf.readUUID()` (16 bytes),
     throwing `IndexOutOfBoundsException: readerIndex(0) + length(8) exceeds writerIndex(1)`.
   - Delegates both methods to `oalgo$writeSpawnData` / `oalgo$readSpawnData` using a
     symmetric presence boolean before `ownerUUID` (`[false, itemBase]` or
     `[true, uuid(16B), itemBase]`).

Preserves `ZipEntry.STORED` + exact CRC32 + size on existing `STORED` entries and directory
entries, uses explicit `DEFLATE` level 6 for compressed entries, validates modified bytecode
with `CheckClassAdapter(..., true)`, verifies full stream/CRC before `8x500ms` atomic
replace, and checks `testzip()`.

Usage:
    python port/tools/patch_swarm_p2i_goety_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p2i_goety_26_4.py --check <mods_dir> [--asm-dir <path>]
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

TARGET_JAR = "goety-3.2.3.jar"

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

public final class SwarmP2iGoetyAsmPatcher {
    private static final int ASM_API = Opcodes.ASM9;
    private static final int DEFLATE_LEVEL = 6;
    private static final int IO_BUF = 65536;

    // 1. PrisonerRenderer
    private static final String PRISONER_RENDERER = "com/Polarice3/Goety/client/render/PrisonerRenderer";
    private static final String GOETY_MOB_RENDERER = "com/Polarice3/Goety/client/render/GoetyMobRenderer";
    private static final String PRISONER = "com/Polarice3/Goety/common/entities/ally/illager/raider/Prisoner";
    private static final String MOB = "net/minecraft/world/entity/Mob";
    private static final String FRUSTUM = "net/minecraft/client/renderer/culling/Frustum";
    private static final String PRISONER_SR_DESC = "(L" + PRISONER + ";L" + FRUSTUM + ";DDD)Z";
    private static final String MOB_SR_6_DESC = "(L" + MOB + ";L" + FRUSTUM + ";DDDF)Z";
    private static final String MOB_SR_5_DESC = "(L" + MOB + ";L" + FRUSTUM + ";DDD)Z";

    // 2. MobUtil / Owned / AbstractSpiderServant
    private static final String MOB_UTIL = "com/Polarice3/Goety/utils/MobUtil";
    private static final String OWNED = "com/Polarice3/Goety/common/entities/neutral/Owned";
    private static final String SPIDER_SERVANT =
        "com/Polarice3/Goety/common/entities/ally/spider/AbstractSpiderServant";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String ENTITY_DESC = "L" + ENTITY + ";";
    private static final String LIVING_ENTITY = "net/minecraft/world/entity/LivingEntity";
    private static final String IS_ALLIED_DESC = "(" + ENTITY_DESC + ")Z";
    private static final String ILLAGER_ALLIES_DESC = "(" + ENTITY_DESC + ENTITY_DESC + ")Z";
    private static final String GUARDED_NAME = "oalgo$guardedIsAlliedTo";
    private static final String GUARDED_DESC = "(" + ENTITY_DESC + ENTITY_DESC + ENTITY_DESC + ")Z";
    private static final String GUARD_FIELD = "oalgo$ALLY_GUARD";
    private static final String THREAD_LOCAL = "java/lang/ThreadLocal";
    private static final String THREAD_LOCAL_DESC = "L" + THREAD_LOCAL + ";";
    private static final String IDENTITY_MAP = "java/util/IdentityHashMap";
    private static final String BOOLEAN = "java/lang/Boolean";
    private static final String BOOLEAN_DESC = "L" + BOOLEAN + ";";
    private static final String THROWABLE = "java/lang/Throwable";

    // 3. AbstractBeam
    private static final String ABSTRACT_BEAM = "com/Polarice3/Goety/common/entities/projectiles/AbstractBeam";
    private static final String REG_BUF = "net/minecraft/network/RegistryFriendlyByteBuf";
    private static final String REG_BUF_DESC = "L" + REG_BUF + ";";
    private static final String FRIENDLY_BUF_DESC = "Lnet/minecraft/network/FriendlyByteBuf;";
    private static final String UUID = "java/util/UUID";
    private static final String UUID_DESC = "L" + UUID + ";";
    private static final String SPAWN_DATA_DESC = "(" + REG_BUF_DESC + ")V";
    private static final String BEAM_HELPER_DESC = "(L" + ABSTRACT_BEAM + ";" + REG_BUF_DESC + ")V";
    private static final String BEAM_WRITE_HELPER = "oalgo$writeSpawnData";
    private static final String BEAM_READ_HELPER = "oalgo$readSpawnData";

    private static final String[] TARGET_ENTRIES = {
        PRISONER_RENDERER + ".class",
        MOB_UTIL + ".class",
        OWNED + ".class",
        SPIDER_SERVANT + ".class",
        ABSTRACT_BEAM + ".class",
    };

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: SwarmP2iGoetyAsmPatcher <apply|check> <jar>");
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
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String entry : TARGET_ENTRIES) {
                ZipEntry ze = zf.getEntry(entry);
                if (ze == null) {
                    throw new FileNotFoundException("Missing " + entry + " in " + fname);
                }
                originals.put(entry, readAll(zf.getInputStream(ze)));
            }
        }

        List<String> notes = new ArrayList<>();
        Map<String, byte[]> replacements = new LinkedHashMap<>();

        putIfChanged(replacements, PRISONER_RENDERER + ".class",
            patchPrisonerRenderer(originals.get(PRISONER_RENDERER + ".class"), notes, apply));
        putIfChanged(replacements, MOB_UTIL + ".class",
            patchMobUtil(originals.get(MOB_UTIL + ".class"), notes, apply));
        putIfChanged(replacements, OWNED + ".class",
            patchOwnedAllies(originals.get(OWNED + ".class"), "OWNED", notes, apply));
        putIfChanged(replacements, SPIDER_SERVANT + ".class",
            patchOwnedAllies(originals.get(SPIDER_SERVANT + ".class"), "SPIDER_SERVANT", notes, apply));
        putIfChanged(replacements, ABSTRACT_BEAM + ".class",
            patchAbstractBeam(originals.get(ABSTRACT_BEAM + ".class"), notes, apply));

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

        Path tmp = jarPath.resolveSibling(fname + ".swarmp2igoety.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp), IO_BUF))) {
                zos.setLevel(DEFLATE_LEVEL);
                boolean hadSig = false;
                Enumeration<? extends ZipEntry> scan = zf.entries();
                while (scan.hasMoreElements()) {
                    if (isSignatureFile(scan.nextElement().getName())) {
                        hadSig = true;
                        break;
                    }
                }
                byte[] copyBuf = new byte[IO_BUF];
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    if (isSignatureFile(name)) {
                        continue;
                    }
                    if (replacements.containsKey(name)) {
                        writeEntryBytes(zos, name, replacements.get(name), in.getMethod(), in.getTime());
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
            }
            verifyZip(tmp);
            moveWithRetry(tmp, jarPath);
            System.out.println(
                "ASM patched " + fname + " (" + replacements.size() + " classes: " + String.join(", ", notes) + ")"
            );
        } finally {
            Files.deleteIfExists(tmp);
        }
        return notes.size();
    }

    private static void putIfChanged(Map<String, byte[]> map, String key, byte[] val) {
        if (val != null) map.put(key, val);
    }

    private static ClassNode readExpanded(byte[] orig) {
        ClassNode cn = new ClassNode(ASM_API);
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] emitVerified(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        return cw.toByteArray();
    }

    // --- 1. PrisonerRenderer ---
    private static byte[] patchPrisonerRenderer(byte[] orig, List<String> notes, boolean apply) {
        ClassNode cn = readExpanded(orig);
        MethodNode sr = requireMethod(cn, "shouldRender", PRISONER_SR_DESC);
        MethodInsnNode badCall = null;
        int badHits = 0;
        int goodHits = 0;
        for (AbstractInsnNode insn : sr.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESPECIAL
                && GOETY_MOB_RENDERER.equals(mi.owner)
                && "shouldRender".equals(mi.name)) {
                if (MOB_SR_6_DESC.equals(mi.desc)) {
                    badHits++;
                    badCall = mi;
                } else if (MOB_SR_5_DESC.equals(mi.desc)) {
                    goodHits++;
                }
            }
        }
        if (badHits == 0 && goodHits == 1) {
            return null;
        }
        if (badHits != 1) {
            throw new IllegalStateException(
                "Unexpected super.shouldRender counts in " + PRISONER_RENDERER + " (6arg=" + badHits + ", 5arg=" + goodHits + ")"
            );
        }
        AbstractInsnNode prev = prevReal(badCall);
        if (prev == null || prev.getOpcode() != Opcodes.FCONST_0 || hasControlTargetBetween(sr, prev, badCall)) {
            throw new IllegalStateException("Expected FCONST_0 immediately before 6-arg super.shouldRender in " + PRISONER_RENDERER);
        }
        notes.add("PRISONER_SHOULD_RENDER_5ARG_SUPER");
        if (!apply) return null;
        sr.instructions.remove(prev);
        badCall.desc = MOB_SR_5_DESC;
        return emitVerified(cn);
    }

    // --- 2a. MobUtil ---
    private static byte[] patchMobUtil(byte[] orig, List<String> notes, boolean apply) {
        ClassNode cn = readExpanded(orig);
        boolean changed = false;

        if (!hasField(cn, GUARD_FIELD, THREAD_LOCAL_DESC)) {
            notes.add("MOB_UTIL_ADD_ALLY_GUARD_FIELD");
            if (apply) {
                cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                    GUARD_FIELD,
                    THREAD_LOCAL_DESC,
                    null,
                    null
                ));
                changed = true;
            }
        }

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null || !putsStaticField(clinit, MOB_UTIL, GUARD_FIELD, THREAD_LOCAL_DESC)) {
            notes.add("MOB_UTIL_INIT_ALLY_GUARD");
            if (apply) {
                InsnList init = new InsnList();
                init.add(new TypeInsnNode(Opcodes.NEW, THREAD_LOCAL));
                init.add(new InsnNode(Opcodes.DUP));
                init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, THREAD_LOCAL, "<init>", "()V", false));
                init.add(new FieldInsnNode(Opcodes.PUTSTATIC, MOB_UTIL, GUARD_FIELD, THREAD_LOCAL_DESC));
                if (clinit == null) {
                    clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
                    clinit.instructions.add(init);
                    clinit.instructions.add(new InsnNode(Opcodes.RETURN));
                    cn.methods.add(clinit);
                } else {
                    clinit.instructions.insertBefore(findReturn(clinit), init);
                }
                changed = true;
            }
        }

        MethodNode helper = findMethod(cn, GUARDED_NAME, GUARDED_DESC);
        if (helper == null || !callsMethod(helper, ENTITY, "isAlliedTo", IS_ALLIED_DESC)
            || !callsMethod(helper, IDENTITY_MAP, "remove", "(Ljava/lang/Object;)Ljava/lang/Object;")) {
            notes.add("MOB_UTIL_ADD_GUARDED_IS_ALLIED_TO");
            if (apply) {
                if (helper != null) cn.methods.remove(helper);
                cn.methods.add(createGuardedIsAlliedTo());
                changed = true;
            }
        }

        MethodNode ia = requireMethod(cn, "illagerAllies", ILLAGER_ALLIES_DESC);
        int guardedCalls = countCalls(ia, MOB_UTIL, GUARDED_NAME, GUARDED_DESC);
        int entAlliedCalls = countVirtualCalls(ia, ENTITY, "isAlliedTo", IS_ALLIED_DESC);
        int livAlliedCalls = countVirtualCalls(ia, LIVING_ENTITY, "isAlliedTo", IS_ALLIED_DESC);

        // 2a-i. Remove symmetric recursive `le.isAlliedTo(a)` (aload 5; aload 0; invokevirtual LivingEntity.isAlliedTo -> iconst_0)
        if (livAlliedCalls == 1) {
            List<AbstractInsnNode> seq = null;
            for (AbstractInsnNode insn : ia.instructions.toArray()) {
                if (isVar(insn, Opcodes.ALOAD, 5)) {
                    AbstractInsnNode i1 = nextReal(insn);
                    AbstractInsnNode i2 = nextReal(i1);
                    AbstractInsnNode i3 = nextReal(i2);
                    if (isVar(i1, Opcodes.ALOAD, 0)
                        && isMethod(i2, Opcodes.INVOKEVIRTUAL, LIVING_ENTITY, "isAlliedTo", IS_ALLIED_DESC)
                        && i3 != null && i3.getOpcode() == Opcodes.IRETURN
                        && !hasControlTargetBetween(ia, insn, i2)) {
                        if (seq != null) throw new IllegalStateException("Multiple recursive le.isAlliedTo(a) in illagerAllies");
                        seq = Arrays.asList(insn, i1, i2);
                    }
                }
            }
            if (seq == null) {
                throw new IllegalStateException("Expected `aload 5; aload 0; LivingEntity.isAlliedTo; ireturn` in illagerAllies");
            }
            notes.add("MOB_UTIL_ILLAGER_ALLIES_DROP_BACK_CALL");
            if (apply) {
                ia.instructions.insertBefore(seq.get(0), new InsnNode(Opcodes.ICONST_0));
                for (AbstractInsnNode n : seq) ia.instructions.remove(n);
                changed = true;
            }
        } else if (livAlliedCalls != 0) {
            throw new IllegalStateException("Unexpected LivingEntity.isAlliedTo count in illagerAllies: " + livAlliedCalls);
        }

        // 2a-ii. Guard the 4 owner-forwarding `a.isAlliedTo(owner)` calls with `oalgo$guardedIsAlliedTo(a, owner, b)`
        if (entAlliedCalls == 4 && guardedCalls == 0) {
            notes.add("MOB_UTIL_ILLAGER_ALLIES_GUARD_4_OWNER_CALLS");
            if (apply) {
                for (AbstractInsnNode insn : ia.instructions.toArray()) {
                    if (isMethod(insn, Opcodes.INVOKEVIRTUAL, ENTITY, "isAlliedTo", IS_ALLIED_DESC)) {
                        ia.instructions.insertBefore(insn, new VarInsnNode(Opcodes.ALOAD, 1));
                        ia.instructions.set(
                            insn,
                            new MethodInsnNode(Opcodes.INVOKESTATIC, MOB_UTIL, GUARDED_NAME, GUARDED_DESC, false)
                        );
                    }
                }
                changed = true;
            }
        } else if (!(entAlliedCalls == 0 && guardedCalls == 4)) {
            throw new IllegalStateException(
                "Unexpected Entity.isAlliedTo counts in illagerAllies (raw=" + entAlliedCalls + ", guarded=" + guardedCalls + ")"
            );
        }

        return changed ? emitVerified(cn) : null;
    }

    private static MethodNode createGuardedIsAlliedTo() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            GUARDED_NAME,
            GUARDED_DESC,
            null,
            null
        );
        LabelNode lFalse = new LabelNode();
        LabelNode lTrue = new LabelNode();
        LabelNode lHaveMap = new LabelNode();
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchAll = new LabelNode();

        m.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchAll, null));

        // if (self == null || other == null) return false;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        // if (self == other) return true;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lTrue));

        // IdentityHashMap map = (IdentityHashMap) oalgo$ALLY_GUARD.get();
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, MOB_UTIL, GUARD_FIELD, THREAD_LOCAL_DESC));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD_LOCAL, "get", "()Ljava/lang/Object;", false));
        m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, IDENTITY_MAP));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveMap));
        m.instructions.add(new TypeInsnNode(Opcodes.NEW, IDENTITY_MAP));
        m.instructions.add(new InsnNode(Opcodes.DUP));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IDENTITY_MAP, "<init>", "()V", false));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, MOB_UTIL, GUARD_FIELD, THREAD_LOCAL_DESC));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD_LOCAL, "set", "(Ljava/lang/Object;)V", false));

        // if (map.put(guard, Boolean.TRUE) != null) return false;
        m.instructions.add(lHaveMap);
        m.instructions.add(new FrameNode(
            Opcodes.F_NEW, 4, new Object[] {ENTITY, ENTITY, ENTITY, IDENTITY_MAP}, 0, new Object[0]
        ));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, BOOLEAN, "TRUE", BOOLEAN_DESC));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, IDENTITY_MAP, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false
        ));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lFalse));

        // try { boolean r = self.isAlliedTo(other); } finally { map.remove(guard); }
        m.instructions.add(tryStart);
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "isAlliedTo", IS_ALLIED_DESC, false));
        m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        m.instructions.add(tryEnd);
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, IDENTITY_MAP, "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", false
        ));
        m.instructions.add(new InsnNode(Opcodes.POP));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));

        m.instructions.add(catchAll);
        m.instructions.add(new FrameNode(
            Opcodes.F_NEW, 4, new Object[] {ENTITY, ENTITY, ENTITY, IDENTITY_MAP}, 1, new Object[] {THROWABLE}
        ));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, IDENTITY_MAP, "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", false
        ));
        m.instructions.add(new InsnNode(Opcodes.POP));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        m.instructions.add(new InsnNode(Opcodes.ATHROW));

        m.instructions.add(lTrue);
        m.instructions.add(new FrameNode(
            Opcodes.F_NEW, 3, new Object[] {ENTITY, ENTITY, ENTITY}, 0, new Object[0]
        ));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));

        m.instructions.add(lFalse);
        m.instructions.add(new FrameNode(
            Opcodes.F_NEW, 3, new Object[] {ENTITY, ENTITY, ENTITY}, 0, new Object[0]
        ));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        return m;
    }

    // --- 2b/2c. Owned & AbstractSpiderServant ---
    private static byte[] patchOwnedAllies(byte[] orig, String tag, List<String> notes, boolean apply) {
        ClassNode cn = readExpanded(orig);
        MethodNode m = requireMethod(cn, "considersEntityAsAlly", IS_ALLIED_DESC);
        int guarded = countCalls(m, MOB_UTIL, GUARDED_NAME, GUARDED_DESC);
        int rawEnt = countVirtualCalls(m, ENTITY, "isAlliedTo", IS_ALLIED_DESC);
        int rawLiv = countVirtualCalls(m, LIVING_ENTITY, "isAlliedTo", IS_ALLIED_DESC);
        if (rawEnt == 0 && rawLiv == 0 && guarded == 2) {
            return null;
        }
        if (!(rawEnt == 1 && rawLiv == 1 && guarded == 0)) {
            throw new IllegalStateException(
                "Unexpected isAlliedTo counts in " + cn.name + ".considersEntityAsAlly "
                    + "(ent=" + rawEnt + ", liv=" + rawLiv + ", guarded=" + guarded + ")"
            );
        }
        notes.add(tag + "_GUARD_OWNER_ALLIED");
        if (!apply) return null;
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && "isAlliedTo".equals(mi.name)
                && IS_ALLIED_DESC.equals(mi.desc)
                && (ENTITY.equals(mi.owner) || LIVING_ENTITY.equals(mi.owner))) {
                m.instructions.insertBefore(mi, new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.set(
                    mi,
                    new MethodInsnNode(Opcodes.INVOKESTATIC, MOB_UTIL, GUARDED_NAME, GUARDED_DESC, false)
                );
            }
        }
        return emitVerified(cn);
    }

    // --- 3. AbstractBeam ---
    private static byte[] patchAbstractBeam(byte[] orig, List<String> notes, boolean apply) {
        ClassNode cn = readExpanded(orig);
        boolean changed = false;

        MethodNode wHelper = findMethod(cn, BEAM_WRITE_HELPER, BEAM_HELPER_DESC);
        if (wHelper == null || !callsMethod(wHelper, REG_BUF, "writeUUID", "(" + UUID_DESC + ")" + FRIENDLY_BUF_DESC)
            || countCalls(wHelper, REG_BUF, "writeBoolean", "(Z)" + FRIENDLY_BUF_DESC) != 3) {
            notes.add("BEAM_ADD_WRITE_HELPER");
            if (apply) {
                if (wHelper != null) cn.methods.remove(wHelper);
                cn.methods.add(createBeamWriteHelper());
                changed = true;
            }
        }

        MethodNode rHelper = findMethod(cn, BEAM_READ_HELPER, BEAM_HELPER_DESC);
        if (rHelper == null || !callsMethod(rHelper, REG_BUF, "readUUID", "()" + UUID_DESC)
            || countCalls(rHelper, REG_BUF, "readBoolean", "()Z") != 2) {
            notes.add("BEAM_ADD_READ_HELPER");
            if (apply) {
                if (rHelper != null) cn.methods.remove(rHelper);
                cn.methods.add(createBeamReadHelper());
                changed = true;
            }
        }

        MethodNode write = requireMethod(cn, "writeSpawnData", SPAWN_DATA_DESC);
        if (!callsMethod(write, ABSTRACT_BEAM, BEAM_WRITE_HELPER, BEAM_HELPER_DESC)) {
            int wu = countCalls(write, REG_BUF, "writeUUID", "(" + UUID_DESC + ")" + FRIENDLY_BUF_DESC);
            int wb = countCalls(write, REG_BUF, "writeBoolean", "(Z)" + FRIENDLY_BUF_DESC);
            if (wu != 1 || wb != 1) {
                throw new IllegalStateException(
                    "Unexpected AbstractBeam.writeSpawnData calls (writeUUID=" + wu + ", writeBoolean=" + wb + ")"
                );
            }
            notes.add("BEAM_DELEGATE_WRITE_SPAWN_DATA");
            if (apply) {
                replaceWithDelegate(write, ABSTRACT_BEAM, BEAM_WRITE_HELPER, BEAM_HELPER_DESC);
                changed = true;
            }
        }

        MethodNode read = requireMethod(cn, "readSpawnData", SPAWN_DATA_DESC);
        if (!callsMethod(read, ABSTRACT_BEAM, BEAM_READ_HELPER, BEAM_HELPER_DESC)) {
            int ru = countCalls(read, REG_BUF, "readUUID", "()" + UUID_DESC);
            int rb = countCalls(read, REG_BUF, "readBoolean", "()Z");
            if (ru != 1 || rb != 1) {
                throw new IllegalStateException(
                    "Unexpected AbstractBeam.readSpawnData calls (readUUID=" + ru + ", readBoolean=" + rb + ")"
                );
            }
            notes.add("BEAM_DELEGATE_READ_SPAWN_DATA");
            if (apply) {
                replaceWithDelegate(read, ABSTRACT_BEAM, BEAM_READ_HELPER, BEAM_HELPER_DESC);
                changed = true;
            }
        }

        return changed ? emitVerified(cn) : null;
    }

    private static void replaceWithDelegate(MethodNode m, String owner, String name, String desc) {
        m.instructions.clear();
        m.tryCatchBlocks = new ArrayList<>();
        m.localVariables = null;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, name, desc, false));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
    }

    private static MethodNode createBeamWriteHelper() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            BEAM_WRITE_HELPER,
            BEAM_HELPER_DESC,
            null,
            null
        );
        LabelNode lNull = new LabelNode();
        LabelNode lItem = new LabelNode();
        // UUID id = self.ownerUUID;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, ABSTRACT_BEAM, "ownerUUID", UUID_DESC));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        // if (id != null) { buf.writeBoolean(true); buf.writeUUID(id); } else { buf.writeBoolean(false); }
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REG_BUF, "writeBoolean", "(Z)" + FRIENDLY_BUF_DESC, false));
        m.instructions.add(new InsnNode(Opcodes.POP));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REG_BUF, "writeUUID", "(" + UUID_DESC + ")" + FRIENDLY_BUF_DESC, false));
        m.instructions.add(new InsnNode(Opcodes.POP));
        m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lItem));

        m.instructions.add(lNull);
        m.instructions.add(new FrameNode(
            Opcodes.F_NEW, 2, new Object[] {ABSTRACT_BEAM, REG_BUF}, 0, new Object[0]
        ));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REG_BUF, "writeBoolean", "(Z)" + FRIENDLY_BUF_DESC, false));
        m.instructions.add(new InsnNode(Opcodes.POP));

        // buf.writeBoolean(self.itemBase);
        m.instructions.add(lItem);
        m.instructions.add(new FrameNode(
            Opcodes.F_NEW, 2, new Object[] {ABSTRACT_BEAM, REG_BUF}, 0, new Object[0]
        ));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, ABSTRACT_BEAM, "itemBase", "Z"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REG_BUF, "writeBoolean", "(Z)" + FRIENDLY_BUF_DESC, false));
        m.instructions.add(new InsnNode(Opcodes.POP));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        return m;
    }

    private static MethodNode createBeamReadHelper() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            BEAM_READ_HELPER,
            BEAM_HELPER_DESC,
            null,
            null
        );
        LabelNode lNoOwner = new LabelNode();
        LabelNode lItem = new LabelNode();
        // if (buf.readBoolean()) { self.ownerUUID = buf.readUUID(); } else { self.ownerUUID = null; }
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REG_BUF, "readBoolean", "()Z", false));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNoOwner));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REG_BUF, "readUUID", "()" + UUID_DESC, false));
        m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, ABSTRACT_BEAM, "ownerUUID", UUID_DESC));
        m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lItem));

        m.instructions.add(lNoOwner);
        m.instructions.add(new FrameNode(
            Opcodes.F_NEW, 2, new Object[] {ABSTRACT_BEAM, REG_BUF}, 0, new Object[0]
        ));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, ABSTRACT_BEAM, "ownerUUID", UUID_DESC));

        // self.itemBase = buf.readBoolean();
        m.instructions.add(lItem);
        m.instructions.add(new FrameNode(
            Opcodes.F_NEW, 2, new Object[] {ABSTRACT_BEAM, REG_BUF}, 0, new Object[0]
        ));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REG_BUF, "readBoolean", "()Z", false));
        m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, ABSTRACT_BEAM, "itemBase", "Z"));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        return m;
    }

    // --- ASM / Zip Helpers ---
    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        if (insn == null) return null;
        for (AbstractInsnNode cur = insn.getNext(); cur != null; cur = cur.getNext()) {
            if (cur.getOpcode() >= 0) return cur;
        }
        return null;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode insn) {
        if (insn == null) return null;
        for (AbstractInsnNode cur = insn.getPrevious(); cur != null; cur = cur.getPrevious()) {
            if (cur.getOpcode() >= 0) return cur;
        }
        return null;
    }

    private static boolean hasControlTargetBetween(MethodNode m, AbstractInsnNode start, AbstractInsnNode end) {
        Set<LabelNode> inner = new HashSet<>();
        for (AbstractInsnNode cur = start.getNext(); cur != null && cur != end; cur = cur.getNext()) {
            if (cur instanceof FrameNode) return true;
            if (cur instanceof LabelNode ln) inner.add(ln);
        }
        if (inner.isEmpty()) return false;
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            if (insn instanceof JumpInsnNode ji && inner.contains(ji.label)) return true;
            if (insn instanceof TableSwitchInsnNode ts) {
                if (inner.contains(ts.dflt)) return true;
                for (LabelNode l : ts.labels) if (inner.contains(l)) return true;
            }
            if (insn instanceof LookupSwitchInsnNode ls) {
                if (inner.contains(ls.dflt)) return true;
                for (LabelNode l : ls.labels) if (inner.contains(l)) return true;
            }
        }
        if (m.tryCatchBlocks != null) {
            for (TryCatchBlockNode tcb : m.tryCatchBlocks) {
                if (inner.contains(tcb.start) || inner.contains(tcb.end) || inner.contains(tcb.handler)) return true;
            }
        }
        return false;
    }

    private static boolean isVar(AbstractInsnNode insn, int opcode, int var) {
        return insn instanceof VarInsnNode vi && vi.getOpcode() == opcode && vi.var == var;
    }

    private static boolean isMethod(AbstractInsnNode insn, int opcode, String owner, String name, String desc) {
        return insn instanceof MethodInsnNode mi && mi.getOpcode() == opcode
            && owner.equals(mi.owner) && name.equals(mi.name) && desc.equals(mi.desc);
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) return true;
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

    private static int countCalls(MethodNode mn, String owner, String name, String desc) {
        int c = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                && owner.equals(mi.owner) && name.equals(mi.name) && desc.equals(mi.desc)) {
                c++;
            }
        }
        return c;
    }

    private static int countVirtualCalls(MethodNode mn, String owner, String name, String desc) {
        int c = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (isMethod(insn, Opcodes.INVOKEVIRTUAL, owner, name, desc)) c++;
        }
        return c;
    }

    private static boolean callsMethod(MethodNode mn, String owner, String name, String desc) {
        return countCalls(mn, owner, name, desc) > 0;
    }

    private static AbstractInsnNode findReturn(MethodNode mn) {
        AbstractInsnNode found = null;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn.getOpcode() == Opcodes.RETURN) found = insn;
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
            byte[] buf = new byte[IO_BUF];
            while (en.hasMoreElements()) {
                try (InputStream is = zf.getInputStream(en.nextElement())) {
                    while (is.read(buf) >= 0) {
                        // verify stream + CRC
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
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"CORRUPT_ZIP: {jar_path.name} -> {bad}")


def run_asm_tool(mode: str, jar_path: Path, asm_dir: str | None) -> int:
    javac = find_executable("javac", DEFAULT_JAVAC_CANDIDATES)
    java = find_executable("java", DEFAULT_JAVA_CANDIDATES)
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_p2i_goety_") as td:
        td_path = Path(td)
        src = td_path / "SwarmP2iGoetyAsmPatcher.java"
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
            [java, "-cp", run_cp, "SwarmP2iGoetyAsmPatcher", mode, str(jar_path)],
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
        description="Swarm Phase 2i-1 Goety crash & spawn-data patcher."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Mods directory (or Goety jar) to patch.")
    group.add_argument("--check", metavar="MODS_DIR", help="Mods directory (or Goety jar) to verify.")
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
