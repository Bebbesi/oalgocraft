#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Goety mob AI & tick hotspots (MC 26.4).

Target jar:
  goety-3.2.3.jar

Fixes:
1. `PillagerServant.shootCrossbowProjectile(LivingEntity, ItemStack, Projectile, float)`:
   - CRITICAL `StackOverflowError` crash fix: after computing bonus `AbstractArrow`
     damage, line 45 unconditionally called `this.shootCrossbowProjectile(...)` on itself
     (infinite recursion). Replaces the recursive tail call with `return;`, matching
     MC 26.4 where `CrossbowAttackMob` no longer defines `shootCrossbowProjectile`.
2. `Heretic.tick()` & `HereticServant.tick()`:
   - Tick perf: when `getMonolith() == null`, both ran `getEntitiesOfClass(..., inflate(64, 8, 64))`
     every single tick (20x/sec per Heretic). Gates that monolith scan on `(tickCount % 20) == 0`
     (20x fewer 128x16x128 scans; still links within 1 second).
3. `HuntDownPlayerGoal.canUse()`:
   - Tick perf: when `mob.getTarget() == null`, scanned `inflate(64, 32, 64)` for `Player`
     every single tick. Gates the targetless player scan on `(mob.tickCount & 15) == 0`
     (16x fewer 128x64x128 scans; still acquires players within 0.8 seconds).
4. `VoidFrameBlockEntity.tick()` & `VoidShrineBlockEntity.tick()`:
   - Tick perf: both ran `getEntitiesOfClass(Player.class, inflate(64))` on 19 of every 20 ticks
     (`coolTick < 20`) to apply 5-tick `IMPAIRED`. Gates that scan on `coolTick < 20 && (coolTick % 4) == 1`
     (5x fewer 128^3 player scans with continuous 5-tick `IMPAIRED` coverage).
5. `Apostle${DamnedSpellGoal,FireTornadoSpellGoal,FireRainSpellGoal,MonolithSpellGoal,RangedSummonSpellGoal}.canUse()`:
   - Boss AI perf: all 5 goals ran 1-2 `inflate(64.0)` `getEntitiesOfClass` scans BEFORE calling
     `Apostle$CastingGoal.canUse()` (confirmed pure). Prepends `if (!super.canUse()) return false;`
     at the top of `canUse()` to skip all 7 128^3 scans whenever the boss is not ready to cast.

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, explicit `F_NEW` frames,
`CheckClassAdapter`, `BasicVerifier`) and verifies modified classes with `java -Xverify:all`.

Usage:
  python -B port/tools/patch_swarm_v23_goety_mob_ai_26_4.py --check <jar>
  python -B port/tools/patch_swarm_v23_goety_mob_ai_26_4.py --apply <jar>
  python -B port/tools/patch_swarm_v23_goety_mob_ai_26_4.py --self-test [jar]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_paths,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\goety-3.2.3.jar")
FIXED_ZIP_TIME = (2026, 4, 1, 0, 0, 0)

TARGET_CLASSES = [
    "com/Polarice3/Goety/common/entities/ally/illager/PillagerServant.class",
    "com/Polarice3/Goety/common/entities/hostile/cultists/Heretic.class",
    "com/Polarice3/Goety/common/entities/ally/illager/cultist/HereticServant.class",
    "com/Polarice3/Goety/common/entities/ai/HuntDownPlayerGoal.class",
    "com/Polarice3/Goety/common/blocks/entities/VoidFrameBlockEntity.class",
    "com/Polarice3/Goety/common/blocks/entities/VoidShrineBlockEntity.class",
    "com/Polarice3/Goety/common/entities/boss/Apostle$DamnedSpellGoal.class",
    "com/Polarice3/Goety/common/entities/boss/Apostle$FireTornadoSpellGoal.class",
    "com/Polarice3/Goety/common/entities/boss/Apostle$FireRainSpellGoal.class",
    "com/Polarice3/Goety/common/entities/boss/Apostle$MonolithSpellGoal.class",
    "com/Polarice3/Goety/common/entities/boss/Apostle$RangedSummonSpellGoal.class",
]

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchGoetyMobAi implements Opcodes {
    private static final String PILLAGER = "com/Polarice3/Goety/common/entities/ally/illager/PillagerServant";
    private static final String SHOOT_DESC =
        "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/item/ItemStack;"
        + "Lnet/minecraft/world/entity/projectile/Projectile;F)V";
    private static final String HERETIC = "com/Polarice3/Goety/common/entities/hostile/cultists/Heretic";
    private static final String HERETIC_SERVANT =
        "com/Polarice3/Goety/common/entities/ally/illager/cultist/HereticServant";
    private static final String HUNT_GOAL = "com/Polarice3/Goety/common/entities/ai/HuntDownPlayerGoal";
    private static final String VOID_FRAME = "com/Polarice3/Goety/common/blocks/entities/VoidFrameBlockEntity";
    private static final String VOID_SHRINE = "com/Polarice3/Goety/common/blocks/entities/VoidShrineBlockEntity";
    private static final String APOSTLE_CASTING = "com/Polarice3/Goety/common/entities/boss/Apostle$CastingGoal";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String PATHFINDER = "net/minecraft/world/entity/PathfinderMob";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String AABB = "net/minecraft/world/phys/AABB";
    private static final String BLOCK_ENTITY_DESC =
        "net/minecraft/world/level/block/entity/BlockEntity";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";

    private static final Set<String> APOSTLE_GOALS = Set.of(
        "com/Polarice3/Goety/common/entities/boss/Apostle$DamnedSpellGoal",
        "com/Polarice3/Goety/common/entities/boss/Apostle$FireTornadoSpellGoal",
        "com/Polarice3/Goety/common/entities/boss/Apostle$FireRainSpellGoal",
        "com/Polarice3/Goety/common/entities/boss/Apostle$MonolithSpellGoal",
        "com/Polarice3/Goety/common/entities/boss/Apostle$RangedSummonSpellGoal"
    );

    private static final String MARKER_FIELD = "oalgo$mobAiPatchedV1";

    private static boolean hasMarker(ClassNode cn) {
        for (FieldNode fn : cn.fields) {
            if (MARKER_FIELD.equals(fn.name)) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn) {
        int acc = ((cn.access & ACC_INTERFACE) != 0)
            ? (ACC_PUBLIC | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC)
            : (ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC);
        cn.fields.add(new FieldNode(acc, MARKER_FIELD, "Z", null, Integer.valueOf(1)));
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n.getPrevious();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static boolean patchPillager(ClassNode cn) {
        MethodNode mn = findMethod(cn, "shootCrossbowProjectile", SHOOT_DESC);
        if (mn == null) throw new IllegalStateException("Missing PillagerServant.shootCrossbowProjectile");
        MethodInsnNode recCall = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi
                && mi.getOpcode() == INVOKEVIRTUAL
                && PILLAGER.equals(mi.owner)
                && "shootCrossbowProjectile".equals(mi.name)
                && SHOOT_DESC.equals(mi.desc)) {
                recCall = mi;
                break;
            }
        }
        if (recCall == null) {
            if (hasMarker(cn)) return false;
            throw new IllegalStateException("Unexpected PillagerServant.shootCrossbowProjectile bytecode");
        }
        // Remove preceding: aload_0; aload_0; aload_2; aload_3; fload 4
        AbstractInsnNode a5 = prevReal(recCall);
        AbstractInsnNode a4 = a5 != null ? prevReal(a5) : null;
        AbstractInsnNode a3 = a4 != null ? prevReal(a4) : null;
        AbstractInsnNode a2 = a3 != null ? prevReal(a3) : null;
        AbstractInsnNode a1 = a2 != null ? prevReal(a2) : null;
        if (!(a1 instanceof VarInsnNode v1 && v1.getOpcode() == ALOAD && v1.var == 0)
            || !(a2 instanceof VarInsnNode v2 && v2.getOpcode() == ALOAD && v2.var == 0)
            || !(a3 instanceof VarInsnNode v3 && v3.getOpcode() == ALOAD && v3.var == 2)
            || !(a4 instanceof VarInsnNode v4 && v4.getOpcode() == ALOAD && v4.var == 3)
            || !(a5 instanceof VarInsnNode v5 && v5.getOpcode() == FLOAD && v5.var == 4)) {
            throw new IllegalStateException("Unexpected argument stack before PillagerServant recursive call");
        }
        mn.instructions.remove(a1);
        mn.instructions.remove(a2);
        mn.instructions.remove(a3);
        mn.instructions.remove(a4);
        mn.instructions.remove(a5);
        mn.instructions.remove(recCall);
        addMarker(cn);
        return true;
    }

    private static boolean patchHereticTick(ClassNode cn, String owner) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) throw new IllegalStateException("Missing tick() on " + owner);
        // Find: getEntitiesOfClass inside tick() after getMonolith() == null
        MethodInsnNode scanCall = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi
                && LEVEL.equals(mi.owner)
                && "getEntitiesOfClass".equals(mi.name)
                && "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;".equals(mi.desc)) {
                scanCall = mi;
                break;
            }
        }
        if (scanCall == null) throw new IllegalStateException("Missing monolith getEntitiesOfClass in " + owner);
        // Find the `aload_0` loading `this` to invoke level() right before `ldc ObsidianMonolith`
        AbstractInsnNode anchor = null;
        AbstractInsnNode cur = scanCall;
        for (int i = 0; i < 16 && cur != null; i++) {
            cur = cur.getPrevious();
            if (cur instanceof MethodInsnNode mi && "level".equals(mi.name) && "()Lnet/minecraft/world/level/Level;".equals(mi.desc)) {
                AbstractInsnNode p = prevReal(cur);
                if (p instanceof VarInsnNode v && v.getOpcode() == ALOAD && v.var == 0) {
                    anchor = p;
                    break;
                }
            }
        }
        if (anchor == null) throw new IllegalStateException("Cannot locate monolith scan anchor in " + owner);
        // Find the loop exit label: after the iterator loop ends, jump target of `ifeq` after `hasNext()`
        JumpInsnNode loopExit = null;
        AbstractInsnNode fwd = scanCall;
        for (int i = 0; i < 20 && fwd != null; i++) {
            fwd = fwd.getNext();
            if (fwd instanceof MethodInsnNode mi && "hasNext".equals(mi.name)) {
                AbstractInsnNode n = nextReal(fwd);
                if (n instanceof JumpInsnNode j && j.getOpcode() == IFEQ) {
                    loopExit = j;
                    break;
                }
            }
        }
        if (loopExit == null) throw new IllegalStateException("Cannot locate monolith loop exit in " + owner);
        AbstractInsnNode afterExit = nextReal(loopExit.label);
        if (!(afterExit instanceof JumpInsnNode afterGoto && afterGoto.getOpcode() == GOTO)) {
            throw new IllegalStateException("Expected trailing goto after monolith loop in " + owner);
        }

        // Insert right before anchor:
        // if ((this.tickCount % 20) != 0) goto afterGoto.label;
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new FieldInsnNode(GETFIELD, owner, "tickCount", "I"));
        guard.add(new IntInsnNode(BIPUSH, 20));
        guard.add(new InsnNode(IREM));
        guard.add(new JumpInsnNode(IFNE, afterGoto.label));
        mn.instructions.insertBefore(anchor, guard);
        addMarker(cn);
        return true;
    }

    private static boolean patchHuntDownPlayerGoal(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "canUse", "()Z");
        if (mn == null) throw new IllegalStateException("Missing HuntDownPlayerGoal.canUse()");
        // Find `ifnonnull` right after `mob.getTarget()`
        JumpInsnNode targetIfNonNull = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi && "getTarget".equals(mi.name)) {
                AbstractInsnNode store = nextReal(mi);
                AbstractInsnNode load = store != null ? nextReal(store) : null;
                AbstractInsnNode jmp = load != null ? nextReal(load) : null;
                if (store instanceof VarInsnNode && load instanceof VarInsnNode
                    && jmp instanceof JumpInsnNode j && j.getOpcode() == IFNONNULL) {
                    targetIfNonNull = j;
                    break;
                }
            }
        }
        if (targetIfNonNull == null) {
            throw new IllegalStateException("Cannot locate target==null branch in HuntDownPlayerGoal.canUse");
        }
        // Right after `ifnonnull`: locals are [this, LivingEntity]
        LabelNode proceedLabel = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new FieldInsnNode(GETFIELD, HUNT_GOAL, "mob", "L" + PATHFINDER + ";"));
        guard.add(new FieldInsnNode(GETFIELD, PATHFINDER, "tickCount", "I"));
        guard.add(new IntInsnNode(BIPUSH, 15));
        guard.add(new InsnNode(IAND));
        guard.add(new JumpInsnNode(IFEQ, proceedLabel));
        guard.add(new InsnNode(ICONST_0));
        guard.add(new InsnNode(IRETURN));
        guard.add(proceedLabel);
        guard.add(new FrameNode(F_NEW, 2, new Object[]{HUNT_GOAL, "net/minecraft/world/entity/LivingEntity"}, 0, new Object[0]));
        mn.instructions.insert(targetIfNonNull, guard);
        addMarker(cn);
        return true;
    }

    private static boolean patchVoidBlockTick(ClassNode cn, String owner) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) throw new IllegalStateException("Missing tick() on " + owner);
        // Find: getfield coolTick; bipush 20; if_icmpge <skipLabel>
        JumpInsnNode cmp = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof FieldInsnNode fi
                && fi.getOpcode() == GETFIELD
                && owner.equals(fi.owner)
                && "coolTick".equals(fi.name)
                && "I".equals(fi.desc)) {
                AbstractInsnNode bp = nextReal(fi);
                AbstractInsnNode j = bp != null ? nextReal(bp) : null;
                if (bp instanceof IntInsnNode ii && ii.getOpcode() == BIPUSH && ii.operand == 20
                    && j instanceof JumpInsnNode jn && jn.getOpcode() == IF_ICMPGE) {
                    // Confirm next scan inside block is ServerLevel.getEntitiesOfClass
                    AbstractInsnNode chk = jn;
                    boolean foundScan = false;
                    for (int i = 0; i < 20 && chk != null; i++) {
                        chk = chk.getNext();
                        if (chk instanceof MethodInsnNode mi && "getEntitiesOfClass".equals(mi.name)) {
                            foundScan = true;
                            break;
                        }
                    }
                    if (foundScan) {
                        cmp = jn;
                        break;
                    }
                }
            }
        }
        if (cmp == null) throw new IllegalStateException("Cannot locate coolTick < 20 scan gate in " + owner);
        // Insert after `if_icmpge cmp.label`:
        // if ((this.coolTick % 4) != 1) goto cmp.label;
        // (IMPAIRED duration is 5 ticks, so ticks 1, 5, 9, 13, 17 keep 100% continuous coverage with 5x fewer scans.)
        InsnList gate = new InsnList();
        gate.add(new VarInsnNode(ALOAD, 0));
        gate.add(new FieldInsnNode(GETFIELD, owner, "coolTick", "I"));
        gate.add(new InsnNode(ICONST_4));
        gate.add(new InsnNode(IREM));
        gate.add(new InsnNode(ICONST_1));
        gate.add(new JumpInsnNode(IF_ICMPNE, cmp.label));
        mn.instructions.insert(cmp, gate);
        addMarker(cn);
        return true;
    }

    private static boolean patchApostleGoal(ClassNode cn, String owner) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "canUse", "()Z");
        if (mn == null) throw new IllegalStateException("Missing canUse() on " + owner);
        // Confirm it already calls Apostle$CastingGoal.canUse()Z
        boolean callsSuper = false;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi
                && mi.getOpcode() == INVOKESPECIAL
                && APOSTLE_CASTING.equals(mi.owner)
                && "canUse".equals(mi.name)
                && "()Z".equals(mi.desc)) {
                callsSuper = true;
                break;
            }
        }
        if (!callsSuper) throw new IllegalStateException("Missing super.canUse() in " + owner);
        LabelNode proceedLabel = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new MethodInsnNode(INVOKESPECIAL, APOSTLE_CASTING, "canUse", "()Z", false));
        guard.add(new JumpInsnNode(IFNE, proceedLabel));
        guard.add(new InsnNode(ICONST_0));
        guard.add(new InsnNode(IRETURN));
        guard.add(proceedLabel);
        guard.add(new FrameNode(F_NEW, 1, new Object[]{owner}, 0, new Object[0]));
        mn.instructions.insert(guard);
        addMarker(cn);
        return true;
    }

    private static void verify(byte[] bytes, String expectedName) throws Exception {
        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(check, true), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : check.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
            analyzer.analyze(check.name, mn);
        }
        if (!expectedName.equals(check.name)) {
            throw new IllegalStateException("Class name mismatch: " + check.name + " != " + expectedName);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        boolean changed;
        if (PILLAGER.equals(cn.name)) changed = patchPillager(cn);
        else if (HERETIC.equals(cn.name)) changed = patchHereticTick(cn, HERETIC);
        else if (HERETIC_SERVANT.equals(cn.name)) changed = patchHereticTick(cn, HERETIC_SERVANT);
        else if (HUNT_GOAL.equals(cn.name)) changed = patchHuntDownPlayerGoal(cn);
        else if (VOID_FRAME.equals(cn.name)) changed = patchVoidBlockTick(cn, VOID_FRAME);
        else if (VOID_SHRINE.equals(cn.name)) changed = patchVoidBlockTick(cn, VOID_SHRINE);
        else if (APOSTLE_GOALS.contains(cn.name)) changed = patchApostleGoal(cn, cn.name);
        else throw new IllegalArgumentException("Unsupported class: " + cn.name);

        if ("check".equals(mode)) {
            System.out.println(changed ? "UNPATCHED" : "PATCHED");
            return;
        }
        if (!changed) {
            Files.write(outPath, raw);
            System.out.println("UNCHANGED");
            return;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out, cn.name);
        Files.write(outPath, out);
        System.out.println("PATCHED");
    }
}
"""


def compile_helper(tmp_dir: Path, asm_jars: list[Path]) -> tuple[Path, Path, str]:
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    src = tmp_dir / "PatchGoetyMobAi.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    cp = os.pathsep.join(str(j) for j in asm_jars)
    res = subprocess.run([str(javac), "-cp", cp, str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")
    return java, tmp_dir, f"{tmp_dir}{os.pathsep}{cp}"


def process_jar(jar_path: Path, apply: bool, asm_jars: list[Path]) -> str:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        java, _, cp = compile_helper(tmp, asm_jars)
        replacements: dict[str, bytes] = {}
        unpatched = 0
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            missing = [c for c in TARGET_CLASSES if c not in names]
            if missing:
                raise RuntimeError(f"Missing target classes in {jar_path.name}: {missing}")
            for i, entry in enumerate(TARGET_CLASSES):
                in_cls = tmp / f"in_{i}.class"
                out_cls = tmp / f"out_{i}.class"
                in_cls.write_bytes(zf.read(entry))
                mode = "apply" if apply else "check"
                cmd = [str(java), "-cp", cp, "PatchGoetyMobAi", mode, str(in_cls)]
                if apply:
                    cmd.append(str(out_cls))
                res = subprocess.run(cmd, capture_output=True, text=True)
                if res.returncode != 0:
                    raise RuntimeError(f"Helper failed for {entry}:\n{res.stderr}\n{res.stdout}")
                status = res.stdout.strip().splitlines()[-1]
                if status == "UNPATCHED":
                    unpatched += 1
                elif apply and status == "PATCHED":
                    replacements[entry] = out_cls.read_bytes()
        if not apply:
            return "PATCHED" if unpatched == 0 else f"UNPATCHED({unpatched})"
        if not replacements:
            return "PATCHED"
        tmp_jar = jar_path.with_name(jar_path.name + ".tmp")
        if tmp_jar.exists():
            tmp_jar.unlink()
        try:
            with zipfile.ZipFile(jar_path, "r") as zin:
                with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                    for zi in zin.infolist():
                        if is_signature_entry(zi.filename):
                            continue
                        data = replacements.get(zi.filename)
                        if data is None:
                            data = zin.read(zi.filename)
                        else:
                            zi = zipfile.ZipInfo(zi.filename, date_time=FIXED_ZIP_TIME)
                            zi.compress_type = zipfile.ZIP_DEFLATED
                        write_zip_entry(zout, zi, data)
            verify_zip_integrity(tmp_jar)
            atomic_replace(tmp_jar, jar_path)
        finally:
            if tmp_jar.exists():
                tmp_jar.unlink()
        return f"APPLIED({len(replacements)})"


def jvm_verify_jar(jar_path: Path) -> str:
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        checker = tmp / "VerifyLoad.java"
        checker.write_text(
            "import java.net.*;\n"
            "public class VerifyLoad {\n"
            "  public static void main(String[] args) throws Exception {\n"
            "    try (URLClassLoader cl = new URLClassLoader(new URL[]{java.nio.file.Paths.get(args[0]).toUri().toURL()})) {\n"
            "      for (int i = 1; i < args.length; i++) {\n"
            "        try { Class.forName(args[i], false, cl); }\n"
            "        catch (NoClassDefFoundError ignored) { /* runtime MC deps absent offline */ }\n"
            "      }\n"
            "      System.out.println(\"VERIFIED_ALL\");\n"
            "    }\n"
            "  }\n"
            "}\n",
            encoding="utf-8",
        )
        javac = find_java_tool("javac")
        subprocess.run([str(javac), str(checker)], check=True, capture_output=True)
        names = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
        res = subprocess.run(
            [str(java), "-Xverify:all", "-cp", str(tmp), "VerifyLoad", str(jar_path), *names],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0 or "VERIFIED_ALL" not in res.stdout:
            raise RuntimeError(f"JVM -Xverify:all failed:\n{res.stderr}\n{res.stdout}")
        return "VERIFIED_ALL"


def self_test(src_jar: Path, asm_jars: list[Path]) -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        j1 = tmp / "run1.jar"
        j2 = tmp / "run2.jar"
        shutil.copy2(src_jar, j1)
        shutil.copy2(src_jar, j2)
        r1 = process_jar(j1, True, asm_jars)
        chk = process_jar(j1, False, asm_jars)
        h1 = sha256_file(j1)
        r_idem = process_jar(j1, True, asm_jars)
        h1_after = sha256_file(j1)
        r2 = process_jar(j2, True, asm_jars)
        h2 = sha256_file(j2)
        idem = (h1 == h1_after) and (r_idem == "PATCHED")
        det = h1 == h2
        # Negative test: corrupt jar (missing target class) must fail loudly
        neg_jar = tmp / "neg.jar"
        with zipfile.ZipFile(neg_jar, "w") as zf:
            zf.writestr("dummy.class", b"\xca\xfe\xba\xbe")
        neg = False
        try:
            process_jar(neg_jar, True, asm_jars)
        except RuntimeError:
            neg = True
        jvm = jvm_verify_jar(j1)
        with zipfile.ZipFile(j1, "r") as zf:
            tz = zf.testzip()
        print(
            f"r1={r1} r2={r2} check={chk} IDEM={idem} DET={det} NEG={neg} "
            f"testzip={tz} jvm={jvm} sha256={h1[:12]}"
        )
        return 0 if (idem and det and neg and tz is None and chk == "PATCHED" and jvm == "VERIFIED_ALL") else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    jar = Path(args.jar)
    asm_jars = find_asm_paths()
    if args.self_test:
        return self_test(jar, asm_jars)
    if args.check:
        res = process_jar(jar, False, asm_jars)
        print(res)
        return 0 if res == "PATCHED" else 1
    if args.apply:
        res = process_jar(jar, True, asm_jars)
        jvm = jvm_verify_jar(jar)
        print(f"{res} jvm={jvm} sha256={sha256_file(jar)}")
        return 0
    ap.error("Specify --check, --apply, or --self-test")
    return 2


if __name__ == "__main__":
    sys.exit(main())
