#!/usr/bin/env python3
"""Swarm Phase 2q JEG Night-of-the-Undead faction disable patcher (MC 26.4).

Deterministic, idempotent --apply / --check patcher targeting
`jegn-1.8.5+neoforge26.4.jar`. Keeps Just Enough Guns and its other 5 default
factions (`the_rattlers`, `nosy_business`, `bad_piggies`, `hell_hogs`,
`lost_souls`) active while disabling only the `night_of_the_undead` faction
on both server and client:

1. `ttv/migami/jeg/faction/GunnerManager.class` (`getConfigFactions()`)
   - Shrinks the hard-coded default faction array from 6 entries to 5 by
     dropping the `night_of_the_undead|...` entry and re-indexing the
     remaining 5 entries (`0..4`).
   - Because `getInstance()`, `getRandomFactionName()`, `GunnerMobSpawner`,
     `TerrorRaidManager`, and `ModCommands` tab completion all read
     `getConfigFactions()`, the faction can no longer be picked for natural
     gunners, patrols, raids, or suggestions. Existing callers null-check
     `getFactionByName("night_of_the_undead")` (`FactionRaidManager` falls
     back to `FactionSpawnHelper.getRandomFaction()`, `HomeRaidTriggerManager`
     ignores unknown omen tags, and `ModCommands` reports an unknown faction).
2. `ttv/migami/jeg/faction/raid/RaidEntity.class` (`<init>`)
   - Changes the default `this.factionName = "night_of_the_undead"` field
     initializer to `"the_rattlers"` so a newly constructed `RaidEntity`
     never defaults to the disabled faction.
3. `data/jeg/advancement/guide/battle/six_fronts.json`
   - Removes the `night_of_the_undead` criterion and requirement entry so
     the `Six Fronts` challenge advancement remains obtainable with the
     5 active factions. Lang entries and `faction_night_of_the_undead.json`
     are preserved so saved worlds and `AdvancementMigration` never break.

Note on the grenade launcher blueprint: JEG 1.8.5 has no registered
`grenade_launcher_blueprint` item (only a stale tooltip lang string). The
gun itself (`jeg:grenade_launcher`) remains craftable via
`data/jeg/recipe/grenade_launcher.json` and obtainable from
`data/jeg/loot_table/chests/faction_raid_reward_3.json`.

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`,
`CheckClassAdapter(..., true)`), writes all 3 modified entries in a single
atomic JAR rewrite (`ZIP_DEFLATED` level 6, preserving `ZipEntry.STORED` +
CRC32 + size on existing `STORED` entries and directories), verifies 0
duplicate ZIP entries + full CRC stream read before `8x500ms` atomic replace,
and checks `testzip()`.

Usage:
    python port/tools/patch_swarm_p2q_jeg_no_notu_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p2q_jeg_no_notu_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from jar_tools import find_asm_paths as find_asm_jars

TARGET_JAR = "jegn-1.8.5+neoforge26.4.jar"
ADVANCEMENT_ENTRY = "data/jeg/advancement/guide/battle/six_fronts.json"
DISABLED_FACTION = "night_of_the_undead"
FALLBACK_FACTION = "the_rattlers"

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
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmP2qJegNoNotuPatcher {
    private static final int ASM_API = Opcodes.ASM9;
    private static final int DEFLATE_LEVEL = 6;
    private static final int IO_BUF = 65536;

    private static final String TARGET_JAR = "jegn-1.8.5+neoforge26.4.jar";
    private static final String GUNNER_MANAGER = "ttv/migami/jeg/faction/GunnerManager.class";
    private static final String RAID_ENTITY = "ttv/migami/jeg/faction/raid/RaidEntity.class";
    private static final String SIX_FRONTS = "data/jeg/advancement/guide/battle/six_fronts.json";
    private static final String DISABLED_FACTION = "night_of_the_undead";
    private static final String DISABLED_PREFIX = DISABLED_FACTION + "|";
    private static final String FALLBACK_FACTION = "the_rattlers";

    private enum Status { OK, PATCHED, PENDING, FAIL }

    private record Result(Status status, String note) {}

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: SwarmP2qJegNoNotuPatcher <apply|check> <mods_dir> <six_fronts_json>");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }
        Path modsDir = Paths.get(args[1]);
        Path sixFrontsPath = Paths.get(args[2]);
        Path jarPath = modsDir.resolve(TARGET_JAR);
        if (!Files.isRegularFile(jarPath)) {
            System.out.println("FAIL: missing jar " + jarPath);
            System.exit(1);
        }

        byte[] newSixFronts = Files.readAllBytes(sixFrontsPath);
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        List<String> notes = new ArrayList<>();
        boolean needPatch = false;

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry gmEntry = zf.getEntry(GUNNER_MANAGER);
            if (gmEntry == null) throw new IllegalStateException("Missing " + GUNNER_MANAGER);
            Result gmRes = patchGunnerManager(readAll(zf.getInputStream(gmEntry)), replacements, apply);
            if (gmRes.status == Status.FAIL) {
                System.out.println("FAIL: " + gmRes.note);
                System.exit(1);
            }
            if (gmRes.status == Status.PENDING) needPatch = true;
            notes.add("GunnerManager=" + gmRes.note);

            ZipEntry reEntry = zf.getEntry(RAID_ENTITY);
            if (reEntry == null) throw new IllegalStateException("Missing " + RAID_ENTITY);
            Result reRes = patchRaidEntity(readAll(zf.getInputStream(reEntry)), replacements, apply);
            if (reRes.status == Status.FAIL) {
                System.out.println("FAIL: " + reRes.note);
                System.exit(1);
            }
            if (reRes.status == Status.PENDING) needPatch = true;
            notes.add("RaidEntity=" + reRes.note);

            ZipEntry sfEntry = zf.getEntry(SIX_FRONTS);
            if (sfEntry == null) throw new IllegalStateException("Missing " + SIX_FRONTS);
            byte[] curSixFronts = readAll(zf.getInputStream(sfEntry));
            if (!Arrays.equals(curSixFronts, newSixFronts)) {
                needPatch = true;
                replacements.put(SIX_FRONTS, newSixFronts);
                notes.add("six_fronts=pending");
            } else {
                notes.add("six_fronts=already_patched");
            }
        }

        if (!needPatch) {
            System.out.println((apply ? "ALREADY_PATCHED: " : "OK: ") + TARGET_JAR + " (" + String.join(", ", notes) + ")");
            System.exit(0);
        }
        if (!apply) {
            System.out.println("PENDING: " + TARGET_JAR + " (" + String.join(", ", notes) + ")");
            System.exit(1);
        }

        long before = Files.size(jarPath);
        rewriteJarEntries(jarPath, replacements);
        long after = Files.size(jarPath);
        System.out.println(
            "PATCHED: " + TARGET_JAR + " (" + before + " -> " + after + " B, entries="
                + replacements.size() + ", " + String.join(", ", notes) + ")"
        );
    }

    private static Result patchGunnerManager(byte[] orig, Map<String, byte[]> out, boolean writeBytes) {
        ClassNode cn = readClass(orig);
        MethodNode mn = findMethod(cn, "getConfigFactions", "()Ljava/util/List;");
        if (mn == null) return new Result(Status.FAIL, "getConfigFactions() not found");

        // Locate `<size> anewarray java/lang/String`
        AbstractInsnNode sizeNode = null;
        int arrayLen = -1;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn.getOpcode() == Opcodes.ANEWARRAY && insn instanceof TypeInsnNode tin
                && "java/lang/String".equals(tin.desc)) {
                AbstractInsnNode prev = prevReal(insn);
                int val = intConstValue(prev);
                if (val > 0) {
                    sizeNode = prev;
                    arrayLen = val;
                    break;
                }
            }
        }
        if (sizeNode == null) return new Result(Status.FAIL, "String[] allocation not found");

        boolean hasDisabled = false;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof LdcInsnNode ldc && ldc.cst instanceof String s
                && s.startsWith(DISABLED_PREFIX)) {
                hasDisabled = true;
                break;
            }
        }
        if (!hasDisabled) {
            if (arrayLen == 5) {
                return new Result(Status.OK, "already_patched(5)");
            }
            return new Result(Status.FAIL, "no disabled entry found but arrayLen=" + arrayLen);
        }
        if (arrayLen != 6) {
            return new Result(Status.FAIL, "unexpected arrayLen=" + arrayLen + " (expected 6)");
        }

        // Collect all 6 `dup; <idx>; ldc <str>; aastore` slots
        record Slot(AbstractInsnNode dup, AbstractInsnNode idx, LdcInsnNode ldc, AbstractInsnNode aastore, String val) {}
        List<Slot> slots = new ArrayList<>();
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn.getOpcode() != Opcodes.AASTORE) continue;
            AbstractInsnNode ldcNode = prevReal(insn);
            if (!(ldcNode instanceof LdcInsnNode ldc) || !(ldc.cst instanceof String s)) continue;
            AbstractInsnNode idxNode = prevReal(ldcNode);
            AbstractInsnNode dupNode = prevReal(idxNode);
            if (dupNode == null || dupNode.getOpcode() != Opcodes.DUP || intConstValue(idxNode) < 0) {
                return new Result(Status.FAIL, "unexpected aastore pattern near: " + s);
            }
            slots.add(new Slot(dupNode, idxNode, ldc, insn, s));
        }
        if (slots.size() != 6) {
            return new Result(Status.FAIL, "expected 6 faction slots, found " + slots.size());
        }

        int removed = 0;
        int newIdx = 0;
        for (Slot slot : slots) {
            if (slot.val.startsWith(DISABLED_PREFIX)) {
                mn.instructions.remove(slot.dup);
                mn.instructions.remove(slot.idx);
                mn.instructions.remove(slot.ldc);
                mn.instructions.remove(slot.aastore);
                removed++;
            } else {
                mn.instructions.set(slot.idx, makeIntConst(newIdx++));
            }
        }
        if (removed != 1 || newIdx != 5) {
            return new Result(Status.FAIL, "removed=" + removed + " newIdx=" + newIdx);
        }
        mn.instructions.set(sizeNode, makeIntConst(5));

        if (writeBytes) {
            out.put(GUNNER_MANAGER, writeAndVerify(cn));
        }
        return new Result(Status.PENDING, "6->5");
    }

    private static Result patchRaidEntity(byte[] orig, Map<String, byte[]> out, boolean writeBytes) {
        ClassNode cn = readClass(orig);
        MethodNode mn = findMethod(cn, "<init>",
            "(Lnet/minecraft/world/entity/EntityType;Lnet/minecraft/world/level/Level;)V");
        if (mn == null) return new Result(Status.FAIL, "RaidEntity.<init> not found");

        LdcInsnNode targetLdc = null;
        boolean alreadyFallback = false;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn.getOpcode() == Opcodes.PUTFIELD && insn instanceof FieldInsnNode fin
                && "ttv/migami/jeg/faction/raid/RaidEntity".equals(fin.owner)
                && "factionName".equals(fin.name)
                && "Ljava/lang/String;".equals(fin.desc)) {
                AbstractInsnNode prev = prevReal(insn);
                if (prev instanceof LdcInsnNode ldc && ldc.cst instanceof String s) {
                    if (DISABLED_FACTION.equals(s)) {
                        targetLdc = ldc;
                    } else if (FALLBACK_FACTION.equals(s)) {
                        alreadyFallback = true;
                    }
                }
            }
        }
        if (targetLdc == null) {
            if (alreadyFallback) return new Result(Status.OK, "already_patched(" + FALLBACK_FACTION + ")");
            return new Result(Status.FAIL, "factionName initializer not found");
        }

        targetLdc.cst = FALLBACK_FACTION;
        if (writeBytes) {
            out.put(RAID_ENTITY, writeAndVerify(cn));
        }
        return new Result(Status.PENDING, DISABLED_FACTION + "->" + FALLBACK_FACTION);
    }

    private static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode(ASM_API);
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        return cw.toByteArray();
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode node) {
        AbstractInsnNode p = node == null ? null : node.getPrevious();
        while (p != null && (p.getType() == AbstractInsnNode.LABEL
            || p.getType() == AbstractInsnNode.LINE
            || p.getType() == AbstractInsnNode.FRAME)) {
            p = p.getPrevious();
        }
        return p;
    }

    private static int intConstValue(AbstractInsnNode node) {
        if (node == null) return -1;
        int op = node.getOpcode();
        if (op >= Opcodes.ICONST_0 && op <= Opcodes.ICONST_5) return op - Opcodes.ICONST_0;
        if (op == Opcodes.BIPUSH || op == Opcodes.SIPUSH) return ((IntInsnNode) node).operand;
        return -1;
    }

    private static AbstractInsnNode makeIntConst(int value) {
        if (value >= 0 && value <= 5) return new InsnNode(Opcodes.ICONST_0 + value);
        return new IntInsnNode(Opcodes.BIPUSH, value);
    }

    private static void rewriteJarEntries(Path jarPath, Map<String, byte[]> replacements)
        throws IOException, InterruptedException {
        String fname = jarPath.getFileName().toString();
        Path tmp = jarPath.resolveSibling(fname + ".swarmp2q.tmp");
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
                Set<String> written = new HashSet<>();
                byte[] copyBuf = new byte[IO_BUF];
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    if (!seen.add(name)) {
                        throw new IOException("Duplicate ZIP entry in " + fname + ": " + name);
                    }
                    if (isSignatureFile(name)) continue;
                    if (replacements.containsKey(name)) {
                        writeEntryBytes(zos, name, replacements.get(name), in.getMethod(), in.getTime());
                        written.add(name);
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
                if (written.size() != replacements.size()) {
                    throw new IOException("Not all replacements written: " + written + " vs " + replacements.keySet());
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
                } catch (AtomicMoveNotSupportedException e) {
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
        if (!name.startsWith("META-INF/")) return false;
        String upper = name.substring("META-INF/".length()).toUpperCase(Locale.ROOT);
        if (upper.indexOf('/') >= 0) return false;
        return upper.endsWith(".SF") || upper.endsWith(".RSA") || upper.endsWith(".DSA") || upper.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] manifestBytes) {
        String text = new String(manifestBytes, StandardCharsets.UTF_8);
        String[] sections = text.split("\\r?\\n\\r?\\n");
        StringBuilder out = new StringBuilder();
        out.append(sections[0]).append("\r\n\r\n");
        return out.toString().getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream bos = new ByteArrayOutputStream();
        byte[] buf = new byte[IO_BUF];
        int n;
        while ((n = is.read(buf)) >= 0) bos.write(buf, 0, n);
        return bos.toByteArray();
    }
}
"""


def find_executable(name: str, candidates: tuple[str, ...]) -> str:
    for cand in candidates:
        if Path(cand).is_file():
            return cand
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}. Checked: {candidates}")


def build_patched_six_fronts(jar_path: Path) -> bytes:
    """Return the updated six_fronts.json bytes with `night_of_the_undead` removed."""
    with zipfile.ZipFile(jar_path, "r") as zf:
        raw = zf.read(ADVANCEMENT_ENTRY)
    eol = "\r\n" if b"\r\n" in raw else "\n"
    trailing = raw.endswith(b"\n")
    data = json.loads(raw.decode("utf-8"))

    criteria = data.get("criteria")
    if not isinstance(criteria, dict):
        raise ValueError(f"{ADVANCEMENT_ENTRY}: missing criteria object")
    requirements = data.get("requirements")
    if not isinstance(requirements, list):
        raise ValueError(f"{ADVANCEMENT_ENTRY}: missing requirements list")

    if DISABLED_FACTION not in criteria and not any(
        isinstance(group, list) and DISABLED_FACTION in group for group in requirements
    ):
        return raw

    criteria.pop(DISABLED_FACTION, None)
    new_requirements = []
    for group in requirements:
        if isinstance(group, list):
            filtered = [item for item in group if item != DISABLED_FACTION]
            if filtered:
                new_requirements.append(filtered)
        else:
            new_requirements.append(group)
    data["requirements"] = new_requirements

    rendered = json.dumps(data, indent=2, ensure_ascii=False)
    if eol == "\r\n":
        rendered = rendered.replace("\n", "\r\n")
    if trailing:
        rendered += eol
    return rendered.encode("utf-8")


def verify_zip_integrity(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        if len(names) != len(set(names)):
            raise RuntimeError(f"Duplicate ZIP entries in {jar_path.name}")
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt ZIP entry {bad} in {jar_path.name}")


def run_patcher(mode: str, mods_dir: Path, asm_dir: str | None) -> int:
    jar_path = mods_dir / TARGET_JAR
    if not jar_path.is_file():
        print(f"FAIL: missing jar {jar_path}", file=sys.stderr)
        return 1

    six_fronts_bytes = build_patched_six_fronts(jar_path)
    javac = find_executable("javac", DEFAULT_JAVAC_CANDIDATES)
    java = find_executable("java", DEFAULT_JAVA_CANDIDATES)
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(asm_jars)

    with tempfile.TemporaryDirectory(prefix="swarm_p2q_") as td:
        td_path = Path(td)
        src = td_path / "SwarmP2qJegNoNotuPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        sf_file = td_path / "six_fronts.json"
        sf_file.write_bytes(six_fronts_bytes)

        comp = subprocess.run(
            [javac, "--release", "21", "-proc:none", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
        )
        if comp.returncode != 0:
            err = (comp.stdout + comp.stderr).decode("utf-8", errors="replace")
            print("javac failed:\n" + err, file=sys.stderr)
            return 2

        run_cp = cp + os.pathsep + str(td_path)
        proc = subprocess.run(
            [java, "-cp", run_cp, "SwarmP2qJegNoNotuPatcher", mode, str(mods_dir), str(sf_file)],
            capture_output=True,
        )
        out = (proc.stdout + proc.stderr).decode("utf-8", errors="replace").strip()
        if out:
            print(out)
        if mode == "apply" and proc.returncode == 0:
            verify_zip_integrity(jar_path)
        return proc.returncode


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Disable only the Night of the Undead faction inside JEG (MC 26.4)."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Apply patch in place inside MODS_DIR.")
    group.add_argument("--check", metavar="MODS_DIR", help="Check whether patch is applied inside MODS_DIR.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    mode = "apply" if args.apply else "check"
    mods_dir = Path(args.apply or args.check)
    if not mods_dir.is_dir():
        print(f"FAIL: mods directory does not exist: {mods_dir}", file=sys.stderr)
        return 2

    t0 = time.monotonic()
    rc = run_patcher(mode, mods_dir, args.asm_dir)
    elapsed = time.monotonic() - t0
    if rc == 0:
        print(f"p2q {mode}: OK ({elapsed:.2f}s)")
    elif mode == "check" and rc == 1:
        print(f"p2q {mode}: PENDING ({elapsed:.2f}s)")
    else:
        print(f"p2q {mode}: FAILED rc={rc} ({elapsed:.2f}s)", file=sys.stderr)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
