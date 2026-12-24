#!/usr/bin/env python3
"""Swarm Wave 4 (MC 26.4) JER preview entity-ID constructor patcher (N27 + N28, `#242`).

Deterministic, idempotent `--apply` / `--check` script for MC 26.4 / NeoForge 26.4.0.32-beta.
Preserves original `ZipEntry` compression (`STORED` + exact CRC32 + size on `STORED`,
directory, and nested `.jar` entries), uses `COMPUTE_MAXS` with explicit `FrameNode`s,
and atomically replaces jars with temporary-file cleanup.

Root causes fixed (Run 13b `latest.log` `L7930-L8652`, 14 `jeresources:mob` `ERROR`s):
  In MC 26.4, `Entity.getId()` throws `IllegalStateException("Tried to access entity ID before
  ID assignment")` when `this.id == 0` (before `Entity.setId()` runs), and `Entity.hashCode()`
  delegates directly to `Entity.getId()`. When `JustEnoughResources` instantiates mobs for
  preview before assigning an entity ID:

  1. `IronsSpellbooks-Suite-26.4.jar` (`N27`, 13 `ERROR`s across `AbstractSpellCastingMob`
     subclasses): `SyncedSpellData.<init>(LivingEntity)` (line 81) called `entity.getId()`.
     - Add `private static synthetic int oalgo$safeGetId(LivingEntity)` returning `-1` for
       `null` or when `Entity.getId()` throws `IllegalStateException`.
     - Route `LivingEntity.getId()` in `SyncedSpellData.<init>(LivingEntity)` to
       `oalgo$safeGetId`.
     - Clear `ACC_FINAL` on `serverPlayerId` and lazily refresh/cache it in
       `getServerPlayerId()` when `serverPlayerId == -1 && livingEntity != null` (once
       `Entity.setId()` runs on real spawned entities, the assigned ID is returned and cached;
       network-deserialized instances have `livingEntity == null` and return the stored field).
     - Route `SyncedSpellData.write(FriendlyByteBuf, SyncedSpellData)`'s `GETFIELD
       serverPlayerId` through `INVOKEVIRTUAL getServerPlayerId()` so serialization always
       emits the refreshed ID.

  2. `Abnormals-Suite-26.4.jar` (`N28`, 1 `ERROR` in `Slabfish.<init>:125`):
     `DynamicInventory.addListener(Listener)` (line 59) inserted `Slabfish` (`this`) into a
     `HashSet<Listener>`, invoking `Entity.hashCode()` -> `Entity.getId()`.
     - Replace `new HashSet<>()` in `DynamicInventory.addListener` with
       `Collections.newSetFromMap(new IdentityHashMap<>())` (same `java.util.Set` contract,
       identity-based hashing/equality matching `Slabfish` & `SlabbyGrabItemGoal` listeners,
       never calls `Entity.hashCode()`/`equals()`; field is transient/unserialized).

Usage:
    python port/tools/patch_swarm_w4_jer_entities_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_w4_jer_entities_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def _default_client_root() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else (Path.home() / "AppData" / "Local")
    return base / "OalgoCraft" / "_client"


def _find_java() -> str:
    candidates: list[Path] = [
        _default_client_root() / "runtime" / "java-25" / "bin" / "java.exe",
    ]
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.append(Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java"))
    for pf_var in ("ProgramFiles", "ProgramW6432"):
        pf = os.environ.get(pf_var)
        if pf:
            adoptium = Path(pf) / "Eclipse Adoptium"
            if adoptium.is_dir():
                for jdk in sorted(adoptium.glob("jdk-21*"), reverse=True):
                    candidates.append(jdk / "bin" / "java.exe")
                for jdk in sorted(adoptium.glob("jdk-25*"), reverse=True):
                    candidates.append(jdk / "bin" / "java.exe")
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return shutil.which("java") or "java"


def _find_javac() -> str:
    candidates: list[Path] = []
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.append(Path(java_home) / "bin" / ("javac.exe" if os.name == "nt" else "javac"))
    for pf_var in ("ProgramFiles", "ProgramW6432"):
        pf = os.environ.get(pf_var)
        if pf:
            adoptium = Path(pf) / "Eclipse Adoptium"
            if adoptium.is_dir():
                for jdk in sorted(adoptium.glob("jdk-21*"), reverse=True):
                    candidates.append(jdk / "bin" / "javac.exe")
                for jdk in sorted(adoptium.glob("jdk-*"), reverse=True):
                    candidates.append(jdk / "bin" / "javac.exe")
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return shutil.which("javac") or "javac"


def _find_asm_jars(asm_dir: str | None) -> list[Path]:
    roots: list[Path] = []
    if asm_dir:
        roots.append(Path(asm_dir))
    else:
        roots.append(_default_client_root() / "libraries" / "org" / "ow2" / "asm")
    for root in roots:
        if not root.exists():
            continue
        jars = sorted(
            p for p in root.rglob("*.jar") if "-sources" not in p.name and "-javadoc" not in p.name
        )
        if jars:
            return jars
    raise FileNotFoundError(f"No OW2 ASM jars found under: {roots}")


JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmW4JerEntitiesPatcher {
    private static final long FIXED_ENTRY_TIME_MS = 1704067200000L; // 2024-01-01T00:00:00Z

    private static final String ISS_JAR = "IronsSpellbooks-Suite-26.4.jar";
    private static final String SSD = "io/redspace/ironsspellbooks/capabilities/magic/SyncedSpellData";
    private static final String SSD_ENTRY = SSD + ".class";
    private static final String LIVING_ENTITY = "net/minecraft/world/entity/LivingEntity";
    private static final String SAFE_ID = "oalgo$safeGetId";
    private static final String SAFE_ID_DESC = "(L" + LIVING_ENTITY + ";)I";

    private static final String ENV_JAR = "Abnormals-Suite-26.4.jar";
    private static final String DI = "com/teamabnormals/environmental/common/slabfish/DynamicInventory";
    private static final String DI_ENTRY = DI + ".class";
    private static final String DI_ADD_DESC = "(L" + DI + "$Listener;)V";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: SwarmW4JerEntitiesPatcher <apply|check> <mods_dir>");
            System.exit(2);
        }
        boolean apply;
        if ("apply".equals(args[0])) {
            apply = true;
        } else if ("check".equals(args[0])) {
            apply = false;
        } else {
            System.err.println("ERROR: mode must be apply or check, got: " + args[0]);
            System.exit(2);
            return;
        }
        Path modsDir = Paths.get(args[1]);
        if (!Files.isDirectory(modsDir)) {
            System.err.println("ERROR: mods directory not found: " + modsDir);
            System.exit(2);
            return;
        }

        int pending = 0;
        int patched = 0;

        int r1 = handleIronsSpellbooks(modsDir.resolve(ISS_JAR), apply);
        if (r1 == 1) {
            if (apply) patched++; else pending++;
        }
        int r2 = handleEnvironmental(modsDir.resolve(ENV_JAR), apply);
        if (r2 == 1) {
            if (apply) patched++; else pending++;
        }

        if (apply) {
            System.out.println("SUMMARY apply: patched_jars=" + patched + " (2 target jars)");
            System.exit(0);
        } else if (pending == 0) {
            System.out.println("SUMMARY check: OK (2/2 jars verified clean)");
            System.exit(0);
        } else {
            System.out.println("SUMMARY check: PENDING jars=" + pending);
            System.exit(1);
        }
    }

    private static int handleIronsSpellbooks(Path jarPath, boolean apply) throws IOException {
        if (!Files.isRegularFile(jarPath)) {
            throw new FileNotFoundException("Missing required jar: " + jarPath);
        }
        byte[] orig;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            orig = readEntry(zf, SSD_ENTRY);
        }
        ClassNode cn = readClass(orig);
        List<String> notes = new ArrayList<>();

        // 1. Clear ACC_FINAL on serverPlayerId so getServerPlayerId() can cache lazy resolution
        FieldNode spIdField = null;
        for (FieldNode fn : cn.fields) {
            if ("serverPlayerId".equals(fn.name) && "I".equals(fn.desc)) {
                spIdField = fn;
                break;
            }
        }
        if (spIdField == null) {
            throw new IllegalStateException("Missing field serverPlayerId:I in " + SSD);
        }
        if ((spIdField.access & Opcodes.ACC_FINAL) != 0) {
            spIdField.access &= ~Opcodes.ACC_FINAL;
            notes.add("serverPlayerId -final");
        }

        // 2. Add private static synthetic int oalgo$safeGetId(LivingEntity)
        if (findMethod(cn, SAFE_ID, SAFE_ID_DESC) == null) {
            MethodNode helper = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    SAFE_ID, SAFE_ID_DESC, null, null);
            LabelNode lTry = new LabelNode();
            LabelNode lEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            helper.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, "java/lang/IllegalStateException"));
            InsnList il = helper.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lTry));
            il.add(new InsnNode(Opcodes.ICONST_M1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lTry);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING_ENTITY, "getId", "()I", false));
            il.add(lEnd);
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lCatch);
            il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/IllegalStateException"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ICONST_M1));
            il.add(new InsnNode(Opcodes.IRETURN));
            helper.maxStack = 1;
            helper.maxLocals = 1;
            cn.methods.add(helper);
            notes.add("+oalgo$safeGetId");
        }

        // 3. Patch <init>(LivingEntity) LivingEntity.getId() -> oalgo$safeGetId
        MethodNode ctor = requireMethod(cn, "<init>", "(L" + LIVING_ENTITY + ";)V", SSD_ENTRY);
        int ctorHits = 0;
        int ctorAlready = 0;
        for (AbstractInsnNode insn : ctor.instructions.toArray()) {
            if (insn instanceof MethodInsnNode min) {
                if (insn.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && LIVING_ENTITY.equals(min.owner) && "getId".equals(min.name) && "()I".equals(min.desc)) {
                    min.setOpcode(Opcodes.INVOKESTATIC);
                    min.owner = SSD;
                    min.name = SAFE_ID;
                    min.desc = SAFE_ID_DESC;
                    min.itf = false;
                    ctorHits++;
                } else if (insn.getOpcode() == Opcodes.INVOKESTATIC
                        && SSD.equals(min.owner) && SAFE_ID.equals(min.name) && SAFE_ID_DESC.equals(min.desc)) {
                    ctorAlready++;
                }
            }
        }
        if (ctorHits == 0 && ctorAlready == 0) {
            throw new IllegalStateException("Expected LivingEntity.getId() not found in " + SSD + ".<init>(LivingEntity)");
        }
        if (ctorHits > 0) {
            notes.add("<init>(LivingEntity): safeGetId x" + ctorHits);
        }

        // 4. Patch getServerPlayerId() to lazily resolve & cache from livingEntity when == -1
        MethodNode getter = requireMethod(cn, "getServerPlayerId", "()I", SSD_ENTRY);
        if (!containsInvoke(getter, Opcodes.INVOKESTATIC, SSD, SAFE_ID, SAFE_ID_DESC)) {
            getter.instructions.clear();
            getter.tryCatchBlocks.clear();
            getter.localVariables = null;
            LabelNode lRet = new LabelNode();
            InsnList il = getter.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, SSD, "serverPlayerId", "I"));
            il.add(new VarInsnNode(Opcodes.ISTORE, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new InsnNode(Opcodes.ICONST_M1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, SSD, "livingEntity", "L" + LIVING_ENTITY + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SSD, SAFE_ID, SAFE_ID_DESC, false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new InsnNode(Opcodes.ICONST_M1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, SSD, "serverPlayerId", "I"));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{SSD, Opcodes.INTEGER}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new InsnNode(Opcodes.IRETURN));
            getter.maxStack = 2;
            getter.maxLocals = 3;
            notes.add("getServerPlayerId: lazy refresh");
        }

        // 5. Patch write(FriendlyByteBuf, SyncedSpellData) to read via getServerPlayerId()
        MethodNode write = requireMethod(cn, "write",
                "(Lnet/minecraft/network/FriendlyByteBuf;L" + SSD + ";)V", SSD_ENTRY);
        int writeHits = 0;
        int writeAlready = 0;
        for (AbstractInsnNode insn : write.instructions.toArray()) {
            if (insn.getOpcode() == Opcodes.GETFIELD && insn instanceof FieldInsnNode fin
                    && SSD.equals(fin.owner) && "serverPlayerId".equals(fin.name) && "I".equals(fin.desc)) {
                write.instructions.set(insn, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SSD, "getServerPlayerId", "()I", false));
                writeHits++;
            } else if (insn.getOpcode() == Opcodes.INVOKEVIRTUAL && insn instanceof MethodInsnNode min
                    && SSD.equals(min.owner) && "getServerPlayerId".equals(min.name) && "()I".equals(min.desc)) {
                writeAlready++;
            }
        }
        if (writeHits == 0 && writeAlready == 0) {
            throw new IllegalStateException("Expected serverPlayerId read not found in " + SSD + ".write");
        }
        if (writeHits > 0) {
            notes.add("write: getServerPlayerId() x" + writeHits);
        }

        if (notes.isEmpty()) {
            System.out.println("OK      " + ISS_JAR);
            return 0;
        }
        byte[] patched = writeClass(cn);
        verifyClassBytes(patched, ISS_JAR + "!" + SSD_ENTRY);
        if (apply) {
            rewriteJar(jarPath, Map.of(SSD_ENTRY, patched));
            System.out.println("PATCHED " + ISS_JAR + " -> SyncedSpellData: " + String.join(", ", notes));
        } else {
            System.out.println("PENDING " + ISS_JAR + " -> SyncedSpellData: " + String.join(", ", notes));
        }
        return 1;
    }

    private static int handleEnvironmental(Path jarPath, boolean apply) throws IOException {
        if (!Files.isRegularFile(jarPath)) {
            throw new FileNotFoundException("Missing required jar: " + jarPath);
        }
        byte[] orig;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            orig = readEntry(zf, DI_ENTRY);
        }
        ClassNode cn = readClass(orig);
        MethodNode add = requireMethod(cn, "addListener", DI_ADD_DESC, DI_ENTRY);

        int hits = 0;
        int already = 0;
        for (AbstractInsnNode insn : add.instructions.toArray()) {
            if (insn.getOpcode() == Opcodes.NEW && insn instanceof TypeInsnNode tin) {
                if ("java/util/HashSet".equals(tin.desc)) {
                    AbstractInsnNode n1 = nextRealInsn(insn);
                    AbstractInsnNode n2 = n1 != null ? nextRealInsn(n1) : null;
                    if (n1 != null && n1.getOpcode() == Opcodes.DUP
                            && n2 != null && n2.getOpcode() == Opcodes.INVOKESPECIAL
                            && n2 instanceof MethodInsnNode min
                            && "java/util/HashSet".equals(min.owner)
                            && "<init>".equals(min.name)
                            && "()V".equals(min.desc)) {
                        tin.desc = "java/util/IdentityHashMap";
                        min.owner = "java/util/IdentityHashMap";
                        add.instructions.insert(n2, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, "java/util/Collections",
                                "newSetFromMap", "(Ljava/util/Map;)Ljava/util/Set;", false));
                        hits++;
                    }
                } else if ("java/util/IdentityHashMap".equals(tin.desc)) {
                    already++;
                }
            }
        }
        if (hits == 0 && already == 0) {
            throw new IllegalStateException("Expected new HashSet<>() not found in " + DI + ".addListener");
        }
        if (hits == 0) {
            System.out.println("OK      " + ENV_JAR);
            return 0;
        }
        byte[] patched = writeClass(cn);
        verifyClassBytes(patched, ENV_JAR + "!" + DI_ENTRY);
        if (apply) {
            rewriteJar(jarPath, Map.of(DI_ENTRY, patched));
            System.out.println("PATCHED " + ENV_JAR + " -> DynamicInventory.addListener: IdentityHashMap set x" + hits);
        } else {
            System.out.println("PENDING " + ENV_JAR + " -> DynamicInventory.addListener: IdentityHashMap set x" + hits);
        }
        return 1;
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------
    private static ClassNode readClass(byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);
        return cn;
    }

    private static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc, String ctx) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) {
            throw new IllegalStateException("Missing method " + name + desc + " in " + ctx);
        }
        return mn;
    }

    private static boolean containsInvoke(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn.getOpcode() == opcode && insn instanceof MethodInsnNode min
                    && owner.equals(min.owner) && name.equals(min.name) && desc.equals(min.desc)) {
                return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode nextRealInsn(AbstractInsnNode n) {
        for (AbstractInsnNode p = n.getNext(); p != null; p = p.getNext()) {
            if (p.getOpcode() >= 0) {
                return p;
            }
        }
        return null;
    }

    private static void verifyClassBytes(byte[] bytes, String name) {
        StringWriter sw = new StringWriter();
        try {
            ClassReader cr = new ClassReader(bytes);
            CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), true);
            cr.accept(cca, 0);
        } catch (Throwable t) {
            t.printStackTrace(new PrintWriter(sw));
            throw new IllegalStateException("CheckClassAdapter failed for " + name + ":\n" + sw, t);
        }
    }

    private static byte[] readEntry(ZipFile zf, String name) throws IOException {
        ZipEntry ze = zf.getEntry(name);
        if (ze == null) {
            throw new FileNotFoundException("Missing entry: " + name + " in " + zf.getName());
        }
        try (InputStream is = zf.getInputStream(ze)) {
            return is.readAllBytes();
        }
    }

    private static void rewriteJar(Path jarPath, Map<String, byte[]> updates) throws IOException {
        Path tmpPath = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmw4jer.tmp");
        try {
            try (ZipFile inZip = new ZipFile(jarPath.toFile());
                 ZipOutputStream outZip = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmpPath)))) {
                Enumeration<? extends ZipEntry> entries = inZip.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry ze = entries.nextElement();
                    String name = ze.getName();
                    byte[] replacement = updates.get(name);
                    byte[] raw;
                    ZipEntry outEntry = new ZipEntry(name);
                    if (replacement != null) {
                        raw = replacement;
                        outEntry.setTime(FIXED_ENTRY_TIME_MS);
                    } else {
                        try (InputStream is = inZip.getInputStream(ze)) {
                            raw = is.readAllBytes();
                        }
                        if (ze.getLastModifiedTime() != null) {
                            outEntry.setLastModifiedTime(ze.getLastModifiedTime());
                        }
                        if (ze.getExtra() != null) {
                            outEntry.setExtra(ze.getExtra());
                        }
                        if (ze.getComment() != null) {
                            outEntry.setComment(ze.getComment());
                        }
                    }
                    boolean keepStored = ze.isDirectory()
                            || ze.getMethod() == ZipEntry.STORED
                            || (replacement != null && name.toLowerCase(Locale.ROOT).endsWith(".jar"));
                    if (keepStored) {
                        CRC32 crc = new CRC32();
                        crc.update(raw);
                        outEntry.setMethod(ZipEntry.STORED);
                        outEntry.setSize(raw.length);
                        outEntry.setCompressedSize(raw.length);
                        outEntry.setCrc(crc.getValue());
                    } else {
                        outEntry.setMethod(ZipEntry.DEFLATED);
                    }
                    outZip.putNextEntry(outEntry);
                    if (raw.length > 0) {
                        outZip.write(raw);
                    }
                    outZip.closeEntry();
                }
            }
            Files.move(tmpPath, jarPath, StandardCopyOption.REPLACE_EXISTING);
        } catch (Throwable t) {
            Files.deleteIfExists(tmpPath);
            throw t;
        }
    }
}
"""


def run_asm(mods_dir: Path, apply: bool, asm_dir: str | None) -> int:
    asm_jars = _find_asm_jars(asm_dir)
    cp = os.pathsep.join(str(p) for p in asm_jars)
    javac = _find_javac()
    java = _find_java()
    with tempfile.TemporaryDirectory(prefix="swarm_w4_jer_") as td:
        td_path = Path(td)
        src = td_path / "SwarmW4JerEntitiesPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        c_res = subprocess.run(
            [javac, "--release", "21", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
        )
        if c_res.returncode != 0:
            out = c_res.stdout.decode("utf-8", errors="replace")
            err = c_res.stderr.decode("utf-8", errors="replace")
            print(f"ERROR: javac failed:\n{out}{err}", file=sys.stderr)
            return 2
        mode = "apply" if apply else "check"
        r_res = subprocess.run(
            [java, "-cp", f"{td_path}{os.pathsep}{cp}", "SwarmW4JerEntitiesPatcher", mode, str(mods_dir)],
            capture_output=True,
        )
        out = r_res.stdout.decode("utf-8", errors="replace").strip()
        err = r_res.stderr.decode("utf-8", errors="replace").strip()
        if out:
            print(out)
        if err:
            print(err, file=sys.stderr)
        return r_res.returncode


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply or check Swarm Wave 4 JER preview entity-ID fixes (N27 + N28)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", metavar="MODS_DIR", help="Apply fixes in MODS_DIR.")
    mode.add_argument("--check", metavar="MODS_DIR", help="Check fixes in MODS_DIR.")
    parser.add_argument("--asm-dir", default=None, help="Optional path to OW2 ASM jars directory.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    apply = args.apply is not None
    mods_dir = Path(args.apply if apply else args.check)
    if not mods_dir.is_dir():
        print(f"ERROR: mods directory not found: {mods_dir}", file=sys.stderr)
        return 2
    return run_asm(mods_dir, apply=apply, asm_dir=args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
