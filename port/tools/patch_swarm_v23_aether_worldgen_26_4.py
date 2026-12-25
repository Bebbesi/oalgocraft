#!/usr/bin/env python3
"""Idempotent, deterministic OW2 ASM 9.x + JSON patcher for Aether-Suite-26.4.jar worldgen fixes (#3618).

Fixes:
  1. deep_aether DARegion.addBiomes: both branches of disable_sacred_lands_biomes returned
     AetherBiomes.SKYROOT_WOODLAND, making sacred_lands + altar_camp/campfire/combiner_corridor +
     more_skyjade_ore unreachable. Fixes the false branch to DABiomes.SACRED_LANDS.
  2. deep_aether DARareRegion.addBiomes: humid cloud band (temp [0.7,1.0], humidity [0.2,1.0],
     depth [-1.5,0.0]) used DABiomes.CLOUD instead of DABiomes.OVERGROWN_CLOUD. Fixes it to
     DABiomes.OVERGROWN_CLOUD so overgrown_cloud actually generates.
  3. aether DimensionClientHooks.renderFogColors: excluded only FogType.LAVA instead of requiring
     FogType.NONE (matching renderNearFog/adjustWeatherFogColors), distorting underwater/powder-snow
     fog below y=60.
  4. aether AetherPortalForcer.createPortal: spiralAround radius 64 -> 16 (vanilla parity), cutting
     worst-case synchronous void chunk scan on first portal entry from ~81 to ~9-16 chunks.
  5. data/aether/worldgen/noise_settings/skylands.json: align depth ("aeroblender:depth") and
     temperature.noise ("aeroblender:temperature") with nested aeroblender's shadowed copy so
     depth-stratified cloud biomes and AeroBlender temperature scaling work.
  6. data/deep_aether/worldgen/structure_set/{altar_camp,campfire,combiner_corridor}.json: replace
     64-bit salts (> Integer.MAX_VALUE) with the valid 32-bit CristelLib salts.
  7. data/aether_villages/worldgen/template_pool/olympic_citadel/olympic_citadel_common.json:
     remove missing aether_villages:olympic_citadel/waystones/olympic_citadel_waystone_0 entry
     (50% roll failure).
  8. data/explore_ruins_aether/worldgen/structure/*.json: cap start_height.max_inclusive from
     below_top (y=223..235 in height=256 dim) to absolute 115 (135 for valkyrie_ship) so ruins
     spawn near skylands terrain (y<=128) rather than floating far above.

Exit codes:
  0: patched (or already patched under --check)
  1: pending changes (under --check) or runtime failure
  2: precondition mismatch (refuses to mutate unexpected JAR contents)
"""

from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tool,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

CLASS_ENTRIES = (
    "io/github/razordevs/deep_aether/world/biomes/DARegion.class",
    "io/github/razordevs/deep_aether/world/biomes/DARareRegion.class",
    "com/aetherteam/aether/client/event/hooks/DimensionClientHooks.class",
    "com/aetherteam/aether/block/portal/AetherPortalForcer.class",
)

SALT_FIXES = {
    "data/deep_aether/worldgen/structure_set/altar_camp.json": (9738476839, 1148542247),
    "data/deep_aether/worldgen/structure_set/campfire.json": (5267354986, 972387690),
    "data/deep_aether/worldgen/structure_set/combiner_corridor.json": (9847685947, 1257751355),
}

SKYLANDS_ENTRY = "data/aether/worldgen/noise_settings/skylands.json"
WAYSTONE_POOL_ENTRY = "data/aether_villages/worldgen/template_pool/olympic_citadel/olympic_citadel_common.json"
MISSING_WAYSTONE_LOC = "aether_villages:olympic_citadel/waystones/olympic_citadel_waystone_0"

EXPLORE_RUINS_CAPS = {
    "data/explore_ruins_aether/worldgen/structure/holy_shrine.json": 115,
    "data/explore_ruins_aether/worldgen/structure/holystone_circle.json": 115,
    "data/explore_ruins_aether/worldgen/structure/moa_nest.json": 115,
    "data/explore_ruins_aether/worldgen/structure/sky_lake.json": 115,
    "data/explore_ruins_aether/worldgen/structure/small_hellfire_dungeon.json": 115,
    "data/explore_ruins_aether/worldgen/structure/valkyrie_library.json": 115,
    "data/explore_ruins_aether/worldgen/structure/valkyrie_ship.json": 135,
}

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public final class PatchAetherWorldgen {
    private static final String RK_DESC = "Lnet/minecraft/resources/ResourceKey;";
    private static final String AETHER_BIOMES = "com/aetherteam/aether/data/resources/registries/AetherBiomes";
    private static final String DA_BIOMES = "io/github/razordevs/deep_aether/world/biomes/DABiomes";
    private static final String FOG_TYPE = "net/minecraft/world/level/material/FogType";
    private static final String FOG_TYPE_DESC = "Lnet/minecraft/world/level/material/FogType;";

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static boolean isFloat(AbstractInsnNode n, float val) {
        if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Float f) {
            return Float.compare(f, val) == 0;
        }
        if (n instanceof InsnNode in) {
            if (val == 0.0f && in.getOpcode() == Opcodes.FCONST_0) return true;
            if (val == 1.0f && in.getOpcode() == Opcodes.FCONST_1) return true;
            if (val == 2.0f && in.getOpcode() == Opcodes.FCONST_2) return true;
        }
        return false;
    }

    // 1. DARegion.addBiomes: fix disable_sacred_lands_biomes false branch -> DABiomes.SACRED_LANDS
    private static boolean patchDARegion(ClassNode cn) {
        MethodNode mn = findMethod(cn, "addBiomes", "(Lnet/minecraft/core/Registry;Ljava/util/function/Consumer;)V");
        int matches = 0;
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && fi.owner.equals("io/github/razordevs/deep_aether/DeepAetherConfig$Common")
                    && fi.name.equals("disable_sacred_lands_biomes")) {
                JumpInsnNode ifeq = null;
                AbstractInsnNode c = n.getNext();
                for (int steps = 0; steps < 12 && c != null; steps++, c = c.getNext()) {
                    if (c instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ) {
                        ifeq = j;
                        break;
                    }
                }
                if (ifeq == null) {
                    throw new IllegalStateException("DARegion: missing IFEQ after disable_sacred_lands_biomes");
                }
                AbstractInsnNode target = nextReal(ifeq.label);
                if (!(target instanceof FieldInsnNode tfi && tfi.getOpcode() == Opcodes.GETSTATIC && tfi.desc.equals(RK_DESC))) {
                    throw new IllegalStateException("DARegion: unexpected target insn at disable_sacred_lands_biomes false branch");
                }
                matches++;
                if (tfi.owner.equals(AETHER_BIOMES) && tfi.name.equals("SKYROOT_WOODLAND")) {
                    tfi.owner = DA_BIOMES;
                    tfi.name = "SACRED_LANDS";
                    changed = true;
                } else if (tfi.owner.equals(DA_BIOMES) && tfi.name.equals("SACRED_LANDS")) {
                    // already patched
                } else {
                    throw new IllegalStateException("DARegion: unexpected field " + tfi.owner + "." + tfi.name);
                }
            }
        }
        if (matches != 1) {
            throw new IllegalStateException("DARegion: expected 1 disable_sacred_lands_biomes branch, got " + matches);
        }
        return changed;
    }

    // 2. DARareRegion.addBiomes: humid cloud band (humidity [0.2f, 1.0f]) -> DABiomes.OVERGROWN_CLOUD
    private static boolean patchDARareRegion(ClassNode cn) {
        MethodNode mn = findMethod(cn, "addBiomes", "(Lnet/minecraft/core/Registry;Ljava/util/function/Consumer;)V");
        int matches = 0;
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isFloat(n, 0.2f)) {
                AbstractInsnNode n2 = nextReal(n.getNext());
                if (!isFloat(n2, 1.0f)) continue;
                AbstractInsnNode c = n2.getNext();
                FieldInsnNode biomeField = null;
                for (int steps = 0; steps < 25 && c != null; steps++, c = c.getNext()) {
                    if (c instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                            && fi.owner.equals(DA_BIOMES) && fi.desc.equals(RK_DESC)
                            && (fi.name.equals("CLOUD") || fi.name.equals("OVERGROWN_CLOUD"))) {
                        biomeField = fi;
                        break;
                    }
                }
                if (biomeField == null) {
                    throw new IllegalStateException("DARareRegion: missing CLOUD/OVERGROWN_CLOUD after [0.2, 1.0] humidity span");
                }
                matches++;
                if (biomeField.name.equals("CLOUD")) {
                    biomeField.name = "OVERGROWN_CLOUD";
                    changed = true;
                }
            }
        }
        if (matches != 1) {
            throw new IllegalStateException("DARareRegion: expected 1 humid [0.2, 1.0] cloud band, got " + matches);
        }
        return changed;
    }

    // 3. DimensionClientHooks.renderFogColors: require FogType.NONE instead of only excluding LAVA
    private static boolean patchDimensionClientHooks(ClassNode cn) {
        MethodNode mn = findMethod(
                cn,
                "renderFogColors",
                "(Lnet/minecraft/client/Camera;FFF)Lorg/apache/commons/lang3/tuple/Triple;"
        );
        int matches = 0;
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals(FOG_TYPE) && fi.desc.equals(FOG_TYPE_DESC)) {
                AbstractInsnNode nxt = nextReal(n.getNext());
                if (!(nxt instanceof JumpInsnNode j)) continue;
                if (fi.name.equals("LAVA") && j.getOpcode() == Opcodes.IF_ACMPEQ) {
                    matches++;
                    fi.name = "NONE";
                    j.setOpcode(Opcodes.IF_ACMPNE);
                    changed = true;
                } else if (fi.name.equals("NONE") && j.getOpcode() == Opcodes.IF_ACMPNE) {
                    matches++;
                } else {
                    throw new IllegalStateException("DimensionClientHooks: unexpected FogType check " + fi.name + " op=" + j.getOpcode());
                }
            }
        }
        if (matches != 1) {
            throw new IllegalStateException("DimensionClientHooks: expected 1 FogType check in renderFogColors, got " + matches);
        }
        return changed;
    }

    // 4. AetherPortalForcer.createPortal: spiralAround radius 64 -> 16
    private static boolean patchPortalForcer(ClassNode cn) {
        MethodNode mn = findMethod(
                cn,
                "createPortal",
                "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction$Axis;)Ljava/util/Optional;"
        );
        int matches = 0;
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("net/minecraft/core/BlockPos")
                    && mi.name.equals("spiralAround")) {
                AbstractInsnNode p1 = prevReal(n.getPrevious()); // SOUTH
                AbstractInsnNode p2 = p1 == null ? null : prevReal(p1.getPrevious()); // EAST
                AbstractInsnNode rad = p2 == null ? null : prevReal(p2.getPrevious()); // BIPUSH 64/16
                if (!(rad instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH)) {
                    throw new IllegalStateException("AetherPortalForcer: unexpected radius insn before spiralAround");
                }
                matches++;
                if (ii.operand == 64) {
                    ii.operand = 16;
                    changed = true;
                } else if (ii.operand == 16) {
                    // already patched
                } else {
                    throw new IllegalStateException("AetherPortalForcer: unexpected spiralAround radius " + ii.operand);
                }
            }
        }
        if (matches != 1) {
            throw new IllegalStateException("AetherPortalForcer: expected 1 spiralAround call in createPortal, got " + matches);
        }
        return changed;
    }

    private static byte[] verifyAndWrite(byte[] original, String kind) throws Exception {
        ClassReader cr = new ClassReader(original);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        boolean changed = switch (kind) {
            case "da_region" -> patchDARegion(cn);
            case "da_rare" -> patchDARareRegion(cn);
            case "fog" -> patchDimensionClientHooks(cn);
            case "portal" -> patchPortalForcer(cn);
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        };

        if (!changed) {
            return null;
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // Static structural verification: CheckClassAdapter + BasicVerifier on every method
        ClassReader vcr = new ClassReader(out);
        ClassNode vcn = new ClassNode();
        vcr.accept(new CheckClassAdapter(vcn, false), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            analyzer.analyze(vcn.name, mn);
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchAetherWorldgen <check|apply> <in_dir> <out_dir>");
            System.exit(2);
        }
        boolean apply = args[0].equals("apply");
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);

        String[][] specs = new String[][]{
            {"da_region", "DARegion.class"},
            {"da_rare", "DARareRegion.class"},
            {"fog", "DimensionClientHooks.class"},
            {"portal", "AetherPortalForcer.class"},
        };

        int pending = 0;
        for (String[] s : specs) {
            byte[] orig = Files.readAllBytes(inDir.resolve(s[1]));
            byte[] patched = verifyAndWrite(orig, s[0]);
            if (patched != null) {
                pending++;
                if (apply) {
                    Files.write(outDir.resolve(s[1]), patched);
                }
                System.out.println("PENDING:" + s[1] + ":" + patched.length);
            } else {
                System.out.println("PATCHED:" + s[1]);
            }
        }
        if (!apply && pending > 0) {
            System.exit(1);
        }
    }
}
"""


def compile_java_patcher(work_dir: Path) -> tuple[Path, str, str]:
    java_exe = str(find_java_tool("java"))
    javac_exe = str(find_java_tool("javac"))
    asm_cp = find_asm_classpath()
    src_file = work_dir / "PatchAetherWorldgen.java"
    src_file.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
    cp = os.pathsep.join([asm_cp, str(work_dir)])
    proc = subprocess.run(
        [javac_exe, "-cp", asm_cp, "-d", str(work_dir), str(src_file)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return work_dir, java_exe, cp


def dump_json(obj: dict) -> bytes:
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def compute_json_replacements(zf: zipfile.ZipFile) -> tuple[dict[str, bytes], list[str]]:
    """Validate preconditions and return replacements for all 12 worldgen JSON entries."""
    repls: dict[str, bytes] = {}
    notes: list[str] = []

    # 5. skylands.json
    if SKYLANDS_ENTRY not in zf.namelist():
        raise ValueError(f"Missing {SKYLANDS_ENTRY}")
    sk = json.loads(zf.read(SKYLANDS_ENTRY).decode("utf-8"))
    nr = sk.get("noise_router")
    if not isinstance(nr, dict) or not isinstance(nr.get("temperature"), dict):
        raise ValueError("skylands.json missing noise_router.temperature")
    depth = nr.get("depth")
    tnoise = nr["temperature"].get("noise")
    if depth not in (0.0, "aeroblender:depth"):
        raise ValueError(f"skylands.json unexpected depth={depth!r}")
    if tnoise not in ("aether:temperature", "aeroblender:temperature"):
        raise ValueError(f"skylands.json unexpected temperature.noise={tnoise!r}")
    if depth != "aeroblender:depth" or tnoise != "aeroblender:temperature":
        nr["depth"] = "aeroblender:depth"
        nr["temperature"]["noise"] = "aeroblender:temperature"
        repls[SKYLANDS_ENTRY] = dump_json(sk)
        notes.append("skylands.json")

    # 6. deep_aether 64-bit salts -> valid 32-bit CristelLib salts
    for entry, (old_salt, new_salt) in SALT_FIXES.items():
        if entry not in zf.namelist():
            raise ValueError(f"Missing {entry}")
        obj = json.loads(zf.read(entry).decode("utf-8"))
        pl = obj.get("placement")
        if not isinstance(pl, dict) or "salt" not in pl:
            raise ValueError(f"{entry} missing placement.salt")
        cur = pl["salt"]
        if cur == old_salt:
            pl["salt"] = new_salt
            repls[entry] = dump_json(obj)
            notes.append(entry.split("/")[-1])
        elif cur != new_salt:
            raise ValueError(f"{entry} unexpected salt={cur!r}")

    # 7. aether_villages missing waystone template pool entry
    if WAYSTONE_POOL_ENTRY not in zf.namelist():
        raise ValueError(f"Missing {WAYSTONE_POOL_ENTRY}")
    wp = json.loads(zf.read(WAYSTONE_POOL_ENTRY).decode("utf-8"))
    elems = wp.get("elements")
    if not isinstance(elems, list) or not elems:
        raise ValueError("olympic_citadel_common.json missing elements")
    kept = [e for e in elems if e.get("element", {}).get("location") != MISSING_WAYSTONE_LOC]
    if not kept:
        raise ValueError("olympic_citadel_common.json would become empty")
    if len(kept) != len(elems):
        wp["elements"] = kept
        repls[WAYSTONE_POOL_ENTRY] = dump_json(wp)
        notes.append("olympic_citadel_common.json")

    # 8. explore_ruins_aether Y caps
    for entry, cap_y in EXPLORE_RUINS_CAPS.items():
        if entry not in zf.namelist():
            raise ValueError(f"Missing {entry}")
        obj = json.loads(zf.read(entry).decode("utf-8"))
        sh = obj.get("start_height")
        if not isinstance(sh, dict) or "max_inclusive" not in sh or "min_inclusive" not in sh:
            raise ValueError(f"{entry} missing uniform start_height")
        mn = sh["min_inclusive"].get("absolute")
        if not isinstance(mn, int) or mn >= cap_y:
            raise ValueError(f"{entry} unexpected min_inclusive={sh['min_inclusive']!r} vs cap={cap_y}")
        mx = sh["max_inclusive"]
        if isinstance(mx, dict) and "below_top" in mx and len(mx) == 1:
            sh["max_inclusive"] = {"absolute": cap_y}
            repls[entry] = dump_json(obj)
            notes.append(entry.split("/")[-1])
        elif mx != {"absolute": cap_y}:
            raise ValueError(f"{entry} unexpected max_inclusive={mx!r}")

    return repls, notes


def run_on_jar(jar_path: Path, apply: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        for ce in CLASS_ENTRIES:
            if ce not in zf.namelist():
                print(f"ERROR: missing class entry {ce} in {jar_path}", file=sys.stderr)
                return 2
        # Verify nested aeroblender provides the referenced density_function & noise
        ab_entry = "META-INF/jarjar/aeroblender-26.4-1.0.0-neoforge.jar"
        if ab_entry not in zf.namelist():
            print(f"ERROR: missing nested {ab_entry}", file=sys.stderr)
            return 2
        with zipfile.ZipFile(io.BytesIO(zf.read(ab_entry)), "r") as abz:
            for req in (
                "data/aeroblender/worldgen/density_function/depth.json",
                "data/aeroblender/worldgen/noise/temperature.json",
            ):
                if req not in abz.namelist():
                    print(f"ERROR: missing {req} inside aeroblender", file=sys.stderr)
                    return 2

        try:
            json_repls, json_notes = compute_json_replacements(zf)
        except ValueError as e:
            print(f"PRECONDITION_MISMATCH: {e}", file=sys.stderr)
            return 2

        with tempfile.TemporaryDirectory(prefix="aether_wg_") as td:
            work_dir = Path(td)
            in_dir = work_dir / "in"
            out_dir = work_dir / "out"
            in_dir.mkdir()
            out_dir.mkdir()
            for ce in CLASS_ENTRIES:
                (in_dir / Path(ce).name).write_bytes(zf.read(ce))

            _, java_exe, cp = compile_java_patcher(work_dir)
            mode = "apply" if apply else "check"
            proc = subprocess.run(
                [java_exe, "-cp", cp, "PatchAetherWorldgen", mode, str(in_dir), str(out_dir)],
                capture_output=True,
                text=True,
            )
            if proc.returncode == 2 or (proc.returncode != 0 and not (not apply and proc.returncode == 1)):
                print(f"ASM_ERROR (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}", file=sys.stderr)
                return 2

            class_repls: dict[str, bytes] = {}
            class_pending = 0
            for line in proc.stdout.splitlines():
                if line.startswith("PENDING:"):
                    class_pending += 1
                    fname = line.split(":")[1]
                    if apply:
                        for ce in CLASS_ENTRIES:
                            if ce.endswith("/" + fname):
                                class_repls[ce] = (out_dir / fname).read_bytes()

    if not apply:
        total_pending = class_pending + len(json_repls)
        if total_pending == 0:
            print(f"CHECK_OK (already patched): {jar_path.name}")
            return 0
        print(f"CHECK_PENDING: classes={class_pending} jsons={len(json_repls)} ({json_notes})")
        return 1

    all_repls = {}
    all_repls.update(class_repls)
    all_repls.update(json_repls)
    if not all_repls:
        print(f"NOOP (already patched): {jar_path.name}")
        return 0

    rewrite_jar_atomic(jar_path, all_repls)
    verify_zip_integrity(jar_path)
    print(f"PATCHED: {jar_path.name} classes={len(class_repls)} jsons={len(json_repls)} sha256={sha256_file(jar_path)}")
    return 0


def run_self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="aether_wg_test_") as td:
        tdir = Path(td)
        a = tdir / "copy_a.jar"
        b = tdir / "copy_b.jar"
        neg = tdir / "neg.jar"
        a.write_bytes(jar_path.read_bytes())
        b.write_bytes(jar_path.read_bytes())
        neg.write_bytes(jar_path.read_bytes())

        # Count nested jarjars before
        with zipfile.ZipFile(a, "r") as z:
            jij_before = sorted(n for n in z.namelist() if n.endswith(".jar"))

        rc1 = run_on_jar(a, apply=True)
        if rc1 != 0:
            print(f"SELF_TEST FAIL: apply copy_a rc={rc1}")
            return 1
        sha1 = sha256_file(a)

        # Idempotency: re-apply must be no-op with identical SHA-256
        rc_chk = run_on_jar(a, apply=False)
        rc2 = run_on_jar(a, apply=True)
        sha2 = sha256_file(a)
        idem = rc_chk == 0 and rc2 == 0 and sha1 == sha2

        # Determinism: fresh apply on copy_b matches copy_a byte-for-byte
        rc3 = run_on_jar(b, apply=True)
        sha3 = sha256_file(b)
        det = rc3 == 0 and sha1 == sha3

        # ZIP & nested JarJar integrity
        zip_ok = True
        bad_jij = 0
        try:
            verify_zip_integrity(a)
        except Exception:
            zip_ok = False
        with zipfile.ZipFile(a, "r") as z:
            jij_after = sorted(n for n in z.namelist() if n.endswith(".jar"))
            if jij_after != jij_before:
                bad_jij += 1
            for jn in jij_after:
                try:
                    with zipfile.ZipFile(io.BytesIO(z.read(jn)), "r") as nz:
                        if nz.testzip() is not None:
                            bad_jij += 1
                except Exception:
                    bad_jij += 1

        # Negative test: corrupt salt in neg.jar -> must return rc=2
        with zipfile.ZipFile(neg, "r") as z:
            bad = json.loads(z.read("data/deep_aether/worldgen/structure_set/altar_camp.json").decode("utf-8"))
        bad["placement"]["salt"] = 42
        rewrite_jar_atomic(neg, {"data/deep_aether/worldgen/structure_set/altar_camp.json": dump_json(bad)})
        rc_neg = run_on_jar(neg, apply=True)
        neg_ok = rc_neg == 2

        print(f"IDEM={idem} DET={det} NEG={neg_ok} zip_ok={zip_ok} bad_jij={bad_jij}")
        return 0 if (idem and det and neg_ok and zip_ok and bad_jij == 0) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", type=Path)
    args = ap.parse_args()

    if args.self_test:
        return run_self_test(args.jar)
    return run_on_jar(args.jar, apply=args.apply)


if __name__ == "__main__":
    raise SystemExit(main())
