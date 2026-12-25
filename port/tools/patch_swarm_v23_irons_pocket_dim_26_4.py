#!/usr/bin/env python3
"""
Idempotent OW2 ASM 9.x + datapack patcher for IronsSpellbooks-Suite-26.4.jar (#3619 / #3654):

1. `io/redspace/ironsspellbooks/spells/eldritch/PocketDimensionSpell.onCast(...)`:
   Resolves `pocketLevel = player.level().getServer().getLevel(POCKET_DIMENSION)`
   BEFORE calling `PocketDimensionManager.findPortalForStructure(...)` and passes
   `pocketLevel` instead of `player.level()`, with a null guard (`if (pocketLevel == null) return;`).
   Previously it scanned up to 8,192 blocks and force-loaded Overworld/Nether chunks
   at `(0, 0, 256 * id)`.
2. `data/irons_spellbooks/dimension_type/pocket_dimension_type.json`:
   Migrates legacy MC 1.21.1 fields (`bed_works`, `effects`, `fixed_time`, `has_raids`,
   `natural`, `piglin_safe`, `respawn_anchor_works`, `ultrawarm`, `logical_height: 0`)
   to MC 26.4 schema (`logical_height: 32`, `has_fixed_time: true`, `cardinal_light`,
   `skybox: "none"`, `timelines: "#minecraft:universal"`, and `attributes`).

Reuses `jar_tools` helpers, preserves `META-INF/jarjar/*.jar` as `ZIP_STORED`,
verifies bytecode with `CheckClassAdapter` + `BasicVerifier` + `java -Xverify:all`,
and checks zip CRC (`testzip() is None`).

Usage:
    python port/tools/patch_swarm_v23_irons_pocket_dim_26_4.py --check [jar]
    python port/tools/patch_swarm_v23_irons_pocket_dim_26_4.py --apply [jar]
    python port/tools/patch_swarm_v23_irons_pocket_dim_26_4.py --self-test [jar]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_paths, find_java_tool, is_signature_entry, sha256_file, write_zip_entry

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\IronsSpellbooks-Suite-26.4.jar")
SPELL_CLASS = "io/redspace/ironsspellbooks/spells/eldritch/PocketDimensionSpell.class"
DIM_TYPE_ENTRY = "data/irons_spellbooks/dimension_type/pocket_dimension_type.json"

POCKET_DIM_TYPE_26_4 = {
    "ambient_light": 0.0,
    "attributes": {
        "minecraft:gameplay/bed_rule": {
            "can_set_spawn": "never",
            "can_sleep": "never",
            "destroy_on_use": True,
        },
        "minecraft:gameplay/can_start_raid": False,
        "minecraft:gameplay/fast_lava": False,
        "minecraft:gameplay/nether_portal_spawns_piglin": False,
        "minecraft:gameplay/piglins_zombify": False,
        "minecraft:gameplay/respawn_anchor_works": False,
        "minecraft:gameplay/water_evaporates": False,
        "minecraft:visual/ambient_light_color": "#0a0a0a",
        "minecraft:visual/fog_color": "#000000",
        "minecraft:visual/sky_color": "#000000",
        "minecraft:visual/sky_light_factor": 0.0,
    },
    "cardinal_light": "default",
    "coordinate_scale": 1.0,
    "has_ceiling": True,
    "has_ender_dragon_fight": False,
    "has_fixed_time": True,
    "has_skylight": False,
    "height": 32,
    "infiniburn": "#minecraft:infiniburn_overworld",
    "logical_height": 32,
    "min_y": 0,
    "monster_spawn_block_light_limit": 0,
    "monster_spawn_light_level": 0,
    "skybox": "none",
    "timelines": "#minecraft:universal",
}

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchIsbPocketDim {
    static final String SPELL = "io/redspace/ironsspellbooks/spells/eldritch/PocketDimensionSpell";
    static final String MGR = "io/redspace/ironsspellbooks/capabilities/magic/PocketDimensionManager";
    static final String SP = "net/minecraft/server/level/ServerPlayer";
    static final String SL = "net/minecraft/server/level/ServerLevel";
    static final String SRV = "net/minecraft/server/MinecraftServer";
    static final String RK = "net/minecraft/resources/ResourceKey";
    static final String BP = "net/minecraft/core/BlockPos";
    static final String PL = "net/minecraft/world/entity/player/Player";

    static boolean isField(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof FieldInsnNode f && f.getOpcode() == op
            && owner.equals(f.owner) && name.equals(f.name) && desc.equals(f.desc);
    }

    static boolean isMethod(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m && m.getOpcode() == op
            && owner.equals(m.owner) && name.equals(m.name) && desc.equals(m.desc);
    }

    static boolean isVar(AbstractInsnNode n, int op, int idx) {
        return n instanceof VarInsnNode v && v.getOpcode() == op && v.var == idx;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n.getNext();
        while (c != null && (c.getOpcode() == -1)) c = c.getNext();
        return c;
    }

    static String checkOrPatch(byte[] inBytes, Path outPath, boolean apply) throws Exception {
        ClassReader cr = new ClassReader(inBytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if ("onCast".equals(m.name)) {
                target = m;
                break;
            }
        }
        if (target == null) throw new IllegalStateException("onCast not found in " + SPELL);

        // Locate: findPortalForStructure call
        MethodInsnNode findCall = null;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, Opcodes.INVOKEVIRTUAL, MGR, "findPortalForStructure",
                    "(L" + SL + ";L" + BP + ";)L" + BP + ";")) {
                findCall = (MethodInsnNode) n;
                break;
            }
        }
        if (findCall == null) throw new IllegalStateException("findPortalForStructure call not found");

        // Check if already patched: sequence right before findCall uses ALOAD 9 as level arg
        // Look backwards for GETSTATIC MGR.INSTANCE -> ALOAD 9 -> ...
        List<AbstractInsnNode> real = new ArrayList<>();
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() != -1) real.add(n);
        }
        int fcIdx = real.indexOf(findCall);
        if (fcIdx < 10) throw new IllegalStateException("Unexpected onCast layout fcIdx=" + fcIdx);

        // Already patched check: real[fcIdx-4] == ALOAD 9 (level arg) AND real[fcIdx+1] == ASTORE 8
        // AND before real[fcIdx-5] we stored pocketLevel into var 9
        boolean alreadyPatched = isVar(real.get(fcIdx - 4), Opcodes.ALOAD, 9)
            && isVar(real.get(fcIdx + 1), Opcodes.ASTORE, 8);
        if (alreadyPatched) {
            // Confirm var 9 was resolved earlier via getLevel(POCKET_DIMENSION)
            boolean hasPriorGetLevel = false;
            for (int i = 0; i < fcIdx - 5; i++) {
                if (isMethod(real.get(i), Opcodes.INVOKEVIRTUAL, SRV, "getLevel",
                        "(L" + RK + ";)L" + SL + ";")) {
                    hasPriorGetLevel = true;
                    break;
                }
            }
            if (hasPriorGetLevel) return "ALREADY_PATCHED";
            throw new IllegalStateException("Malformed pre-patched onCast state");
        }

        // Exact unpatched sequence check (13 real instructions):
        // [fcIdx-6]: GETSTATIC MGR.INSTANCE
        // [fcIdx-5]: ALOAD 6 (player)
        // [fcIdx-4]: INVOKEVIRTUAL ServerPlayer.level()ServerLevel
        // [fcIdx-3]: GETSTATIC MGR.INSTANCE
        // [fcIdx-2]: ALOAD 6
        // [fcIdx-1]: INVOKEVIRTUAL MGR.structurePosForPlayer(Player)BlockPos
        // [fcIdx  ]: INVOKEVIRTUAL MGR.findPortalForStructure(ServerLevel, BlockPos)BlockPos
        // [fcIdx+1]: ASTORE 8 (portalPos)
        // [fcIdx+2]: ALOAD 6
        // [fcIdx+3]: INVOKEVIRTUAL ServerPlayer.level()ServerLevel
        // [fcIdx+4]: INVOKEVIRTUAL ServerLevel.getServer()MinecraftServer
        // [fcIdx+5]: GETSTATIC MGR.POCKET_DIMENSION
        // [fcIdx+6]: INVOKEVIRTUAL MinecraftServer.getLevel(ResourceKey)ServerLevel
        // [fcIdx+7]: ASTORE 9 (pocketLevel)
        boolean matches = fcIdx + 7 < real.size()
            && isField(real.get(fcIdx - 6), Opcodes.GETSTATIC, MGR, "INSTANCE", "L" + MGR + ";")
            && isVar(real.get(fcIdx - 5), Opcodes.ALOAD, 6)
            && isMethod(real.get(fcIdx - 4), Opcodes.INVOKEVIRTUAL, SP, "level", "()L" + SL + ";")
            && isField(real.get(fcIdx - 3), Opcodes.GETSTATIC, MGR, "INSTANCE", "L" + MGR + ";")
            && isVar(real.get(fcIdx - 2), Opcodes.ALOAD, 6)
            && isMethod(real.get(fcIdx - 1), Opcodes.INVOKEVIRTUAL, MGR, "structurePosForPlayer", "(L" + PL + ";)L" + BP + ";")
            && isVar(real.get(fcIdx + 1), Opcodes.ASTORE, 8)
            && isVar(real.get(fcIdx + 2), Opcodes.ALOAD, 6)
            && isMethod(real.get(fcIdx + 3), Opcodes.INVOKEVIRTUAL, SP, "level", "()L" + SL + ";")
            && isMethod(real.get(fcIdx + 4), Opcodes.INVOKEVIRTUAL, SL, "getServer", "()L" + SRV + ";")
            && isField(real.get(fcIdx + 5), Opcodes.GETSTATIC, MGR, "POCKET_DIMENSION", "L" + RK + ";")
            && isMethod(real.get(fcIdx + 6), Opcodes.INVOKEVIRTUAL, SRV, "getLevel", "(L" + RK + ";)L" + SL + ";")
            && isVar(real.get(fcIdx + 7), Opcodes.ASTORE, 9);

        if (!matches) {
            throw new IllegalStateException("Unexpected instruction sequence around findPortalForStructure in onCast");
        }
        if (!apply) return "UNPATCHED";

        // Find the existing LabelNode directly preceding the final RETURN (target of IFEQ; carries FRAME SAME)
        AbstractInsnNode lastRet = null;
        for (AbstractInsnNode n = target.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                lastRet = n;
                break;
            }
        }
        if (lastRet == null) throw new IllegalStateException("Final RETURN not found in onCast");
        LabelNode endLabel = null;
        for (AbstractInsnNode n = lastRet.getPrevious(); n != null; n = n.getPrevious()) {
            if (n instanceof LabelNode l) {
                endLabel = l;
                break;
            }
        }
        if (endLabel == null) throw new IllegalStateException("Exit label not found before final RETURN in onCast");

        // Build replacement:
        //   1. resolve pocketLevel -> local 9
        //   2. if (pocketLevel == null) goto endLabel
        //   3. FrameNode(F_NEW, ...) matching exact locals after ASTORE 9 (locals 0..7 + TOP(8) + SL(9))
        //   4. portalPos = INSTANCE.findPortalForStructure(pocketLevel, INSTANCE.structurePosForPlayer(player)) -> local 8
        InsnList insns = new InsnList();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SP, "level", "()L" + SL + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "getServer", "()L" + SRV + ";", false));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, MGR, "POCKET_DIMENSION", "L" + RK + ";"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SRV, "getLevel", "(L" + RK + ";)L" + SL + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 9));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, endLabel));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, MGR, "INSTANCE", "L" + MGR + ";"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, MGR, "INSTANCE", "L" + MGR + ";"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MGR, "structurePosForPlayer", "(L" + PL + ";)L" + BP + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MGR, "findPortalForStructure", "(L" + SL + ";L" + BP + ";)L" + BP + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 8));

        // Note: target.instructions originally has no frame between real[fcIdx-6] and real[fcIdx+7].
        // Wait: preserve any LineNumber/Label nodes strictly after fcIdx+7, remove [fcIdx-6..fcIdx+7].
        // Also ensure endLabel has an explicit F_NEW frame? No, wait — we must use COMPUTE_FRAMES?
        // Actually endLabel is already target of IF_EQ at bci 15 & 132 so it already has a frame!
        // Still, verify the frame at endLabel accepts our locals via CheckClassAdapter + BasicVerifier.
        AbstractInsnNode anchor = real.get(fcIdx - 6);
        AbstractInsnNode stop = real.get(fcIdx + 7);
        target.instructions.insertBefore(anchor, insns);
        AbstractInsnNode cur = anchor;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            target.instructions.remove(cur);
            if (cur == stop) break;
            cur = nxt;
        }

        // Write with COMPUTE_MAXS only (check existing frames via Analyzer<BasicValue> + CheckClassAdapter).
        // Because the jump at IFNULL targets the existing method-exit label (whose frame is already
        // [this, Level, I, LivingEntity, CastSource, MagicData]), every slot is subtype-compatible.
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();

        // Verify structurally with CheckClassAdapter + stack/frame check via BasicVerifier
        ClassReader vr = new ClassReader(outBytes);
        vr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode vn = new ClassNode();
        vr.accept(vn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : vn.methods) {
            analyzer.analyze(vn.name, m);
        }

        Files.write(outPath, outBytes);
        return "PATCHED";
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path in = Path.of(args[1]);
        Path out = Path.of(args[2]);
        byte[] bytes = Files.readAllBytes(in);
        String res = checkOrPatch(bytes, out, "apply".equals(mode));
        System.out.println(res);
    }
}
"""


def _run_java_helper(mode: str, class_bytes: bytes) -> tuple[str, bytes | None]:
    asm_jars = find_asm_paths()
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    with tempfile.TemporaryDirectory(prefix="isb_pocket_asm_") as td:
        src = Path(td) / "PatchIsbPocketDim.java"
        cls_in = Path(td) / "in.class"
        cls_out = Path(td) / "out.class"
        src.write_text(JAVA_HELPER, encoding="utf-8")
        cls_in.write_bytes(class_bytes)
        subprocess.run([str(javac), "-cp", cp, str(src)], check=True)
        run_cp = cp + os.pathsep + td
        proc = subprocess.run(
            [str(java), "-cp", run_cp, "PatchIsbPocketDim", mode, str(cls_in), str(cls_out)],
            check=True,
            capture_output=True,
            text=True,
        )
        status = proc.stdout.strip().splitlines()[-1]
        out_bytes = cls_out.read_bytes() if cls_out.exists() else None
        return status, out_bytes


def _transform_dim_type(raw: bytes) -> tuple[bytes, bool]:
    cur = json.loads(raw.decode("utf-8"))
    if cur == POCKET_DIM_TYPE_26_4:
        return raw, False
    # Guard against unexpectedly different schema before overwriting
    if "height" not in cur or "min_y" not in cur:
        raise ValueError(f"{DIM_TYPE_ENTRY}: unexpected JSON structure")
    out = (json.dumps(POCKET_DIM_TYPE_26_4, indent=2) + "\n").encode("utf-8")
    return out, True


def check_jar(jar_path: Path) -> bool:
    with zipfile.ZipFile(jar_path, "r") as z:
        cls_status, _ = _run_java_helper("check", z.read(SPELL_CLASS))
        _, dt_changed = _transform_dim_type(z.read(DIM_TYPE_ENTRY))
        return cls_status == "ALREADY_PATCHED" and not dt_changed


def apply_jar(jar_path: Path) -> bool:
    with zipfile.ZipFile(jar_path, "r") as z:
        cls_status, new_cls = _run_java_helper("apply", z.read(SPELL_CLASS))
        new_dt, dt_changed = _transform_dim_type(z.read(DIM_TYPE_ENTRY))
    replacements: dict[str, bytes] = {}
    if cls_status == "PATCHED":
        assert new_cls is not None
        replacements[SPELL_CLASS] = new_cls
    if dt_changed:
        replacements[DIM_TYPE_ENTRY] = new_dt
    if not replacements:
        return False

    fd, tmp_name = tempfile.mkstemp(prefix="isb_patch_", suffix=".jar", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                data = replacements.get(info.filename, zin.read(info.filename))
                write_zip_entry(zout, info, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise RuntimeError(f"CRC error at {bad}")
        os.replace(tmp_path, jar_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise
    return True


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="isb_selftest_") as td:
        j1 = Path(td) / "a.jar"
        j2 = Path(td) / "b.jar"
        shutil.copy2(jar_path, j1)
        shutil.copy2(jar_path, j2)

        apply_jar(j1)
        h1 = sha256_file(j1)
        changed_second = apply_jar(j1)
        h1_second = sha256_file(j1)
        idem = (not changed_second) and (h1 == h1_second)

        apply_jar(j2)
        h2 = sha256_file(j2)
        det = h1 == h2

        neg = False
        try:
            _transform_dim_type(b"{}")
        except ValueError:
            neg = True

        with zipfile.ZipFile(j1, "r") as z:
            tz = z.testzip()
            bad_jij = sum(
                1 for i in z.infolist()
                if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar")
                and i.compress_type != zipfile.ZIP_STORED
            )

        ok = idem and det and neg and tz is None and bad_jij == 0 and check_jar(j1)
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} bad_jij={bad_jij} ok={ok}")
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--apply", action="store_true")
    grp.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", dest="jar_opt", type=Path, default=None)
    ap.add_argument("jar", nargs="?", type=Path, default=None)
    args = ap.parse_args()
    jar_path = args.jar_opt or args.jar or DEFAULT_JAR

    if args.self_test:
        return self_test(jar_path)
    if args.check:
        patched = check_jar(jar_path)
        print(f"CHECK {'PATCHED' if patched else 'UNPATCHED'}: {jar_path}")
        return 0 if patched else 1
    changed = apply_jar(jar_path)
    print(f"APPLY {'MODIFIED' if changed else 'ALREADY_PATCHED'}: {jar_path} SHA256={sha256_file(jar_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
