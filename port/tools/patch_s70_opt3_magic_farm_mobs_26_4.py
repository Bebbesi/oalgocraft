#!/usr/bin/env python3
"""s70-opt-3 Additive Java 25 / MC 26.4 Optimization Patcher (Magic, Farm & Mob Suites).

Applies strictly additive, verified bytecode + lossless JSON/asset optimizations
on top of the restored #1308 patchers without touching:
  - Occultism lang JSONs (owned by s70-fix-2)
  - IceAndFire PNG textures (owned by s70-vram-4)
  - IronsSpellbooks PatreonHandler.class (owned by s70-fix-5)

Targets (opt-in: processes whichever target JARs exist in --mods or explicit args):
  1. IceAndFire-Suite-26.4.jar
     - EntityDeathWorm.tick(): guard unconditional per-tick refreshDimensions() behind
       oalgo$lastScale float cache via oalgo$maybeRefreshDimensions() (matches existing
       EntityDragonBase / EntitySeaSerpent guards; 20 Hz -> 0 Hz when scale unchanged).
  2. Cataclysm-Suite-26.4.jar
     - AbstractDeepling.tick(): skip refreshDimensions() when getDeeplingSwim() did not
       change (retarget IFNE/IFEQ directly to existing post-refresh frame label).
     - assets/cataclysm/sounds.json: set "stream": true on 31 unstreamed boss music
       discs/themes & long one-shot SFX >=140 KB (~58.1 MiB compressed / ~600+ MiB PCM).
       Preserves shredder_loop (122 KB short loop) unstreamed.
     - Lossless OGG dedup: remap ignis_poke -> cataclysm:entity/attack_swing and drop
       exact SHA-1 duplicate assets/cataclysm/sounds/entity/ignis_poke.ogg (5,911 B).
  3. mowziesmobs-26.4-1.8.2.jar
     - assets/mowziesmobs/sounds.json: set "stream": true on 5 unstreamed tracks/long SFX
       (music.petiole, frostmaw.icebreath, block.gong, music.black_pink,
       sculptor.make_gauntlet; ~2,086 KB compressed / ~20+ MiB PCM).
     - Lossless OGG dedup: remap geomancy.rumble2 -> mowziesmobs:effects/geomancy/rumble_1
       and drop exact SHA-1 duplicate rumble_2.ogg (31,600 B).
  4. IronsSpellbooks-Suite-26.4.jar
     - ScrollForgeMenu: strip leftover unconditional System.out.println debug spam.
     - assets/irons_spellbooks/sounds.json: set "stream": true on entity.dead_king.resurrect
       (123 KB / ~1.2 MiB PCM).
     - Lossless OGG dedup: drop proven-unreferenced exact SHA-1 duplicates spider_bite_01.ogg
       (7,040 B == bite_01.ogg) and fire_boss_spawn.ogg (15,699 B == fire_boss_summon_scythe.ogg).
  5. ArsNouveau-Suite-26.4.jar
     - ScryerPlanariumTile: strip leftover unconditional System.out.println(Object).
     - ParticleTypeProperty: strip both leftover System.out.println calls in null-data branch.
     - data/ars_additions/worldgen/processor_list/nexus_tower.json: deduplicate exact
       duplicate rule (33 -> 32 rules).
     - assets/ars_nouveau/sounds.json: set "stream": true on ea_finish (156 KB one-shot).
  6. hexerei-26.4.jar
     - Strip 10 leftover unconditional System.out.println debug calls across BroomContainer,
       CofferContainer, CrowContainer, DipperContainer, HerbJarContainer, ItemStackContainer,
       MixingCauldronContainer, OwlContainer, PestleAndMortarContainer, and
       CourierPackageItem$PackageInvWrapper.
  7. ForbiddenArcanus-Suite-26.4.jar
     - QuantumInjectorBlockEntity: cache uncached EssenceType.values() call introduced by
       #1308 via lazy $s70$get$essenceTypes() helper (explicit F_SAME1 frame, zero <clinit>).
     - assets/forbidden_arcanus/sounds.json: set "stream": true on entity.energy_ball.hit
       (139 KB) and entity.energy_ball.launch (127 KB).
  8. friendsandfoes-neoforge-5.0.7+mc26.4.jar
     - Lossless OGG dedup via sounds.json aliasing (4 exact SHA-1 groups:
       glare/shake{1,2,3} -> glare/rustle{1,2,3}, tuff_golem/wake -> tuff_golem/sleep;
       -83,381 B raw).
  9. Nourished-Suite-26.4.jar
     - Drop proven-unreferenced duplicate assets/marieslib/textures/marieslib_icon.png
       (120,005 B, exact SHA-1 match to root marieslib_icon.png used by neoforge.mods.toml).

Hard invariants:
  - ClassReader(raw).accept(cn, 0) + ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY
    (NEVER COMPUTE_FRAMES or EXPAND_FRAMES).
  - Explicit FrameNode (F_APPEND / F_SAME1) on every inserted branch target.
  - Built-in OW2 ASM CheckClassAdapter + Analyzer(BasicVerifier) on every output class.
  - Strips META-INF/*.{SF,RSA,DSA,EC}; preserves ZIP_STORED on META-INF/jarjar/*.jar
    and originally stored entries; atomic temp-file write; strict idempotency.

Usage:
  py -3.14 port/tools/patch_s70_opt3_magic_farm_mobs_26_4.py --mods <dir> --check
  py -3.14 port/tools/patch_s70_opt3_magic_farm_mobs_26_4.py --mods <dir> --apply
  py -3.14 port/tools/patch_s70_opt3_magic_farm_mobs_26_4.py --check <jar_or_dir>...
  py -3.14 port/tools/patch_s70_opt3_magic_farm_mobs_26_4.py --apply <jar_or_dir>...
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (  # noqa: E402
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

MARKER = "oalgo$s70Opt3Patched"
MARKER_BYTES = MARKER.encode("utf-8")

CATACLYSM_STREAM_EVENTS = (
    "ignis_music_disc",
    "leviathan_music",
    "monstrosity_music",
    "enderguardian_music_disc",
    "ignis_music_1",
    "remnant_music",
    "harbinger_music",
    "scylla_music",
    "scylla_music_disc",
    "the_cataclysmfarer",
    "leviathan_music_2",
    "maledictus_music",
    "maledictus_music_disc",
    "ignis_music_2",
    "ignis_music_3",
    "enderguardian_music_2",
    "leviathan_music_1",
    "enderguardian_music_1",
    "black_hole_loop",
    "scylla_death",
    "prowler_idle",
    "abyss_blast",
    "sandstorm",
    "black_hole_opening",
    "remnant_death",
    "enderguardianattack",
    "portal_abyss_blast",
    "crab_death",
    "super_lightning_strike",
    "black_hole_closing",
    "revenant_death",
)

MOWZIES_STREAM_EVENTS = (
    "music.petiole",
    "frostmaw.icebreath",
    "block.gong",
    "music.black_pink",
    "sculptor.make_gauntlet",
)

AN_STREAM_EVENTS = ("ea_finish",)
FA_STREAM_EVENTS = ("entity.energy_ball.hit", "entity.energy_ball.launch")
ISS_STREAM_EVENTS = ("entity.dead_king.resurrect",)

# OGG dedup: (sounds_json_path, namespace, {old_sound_id: new_sound_id}, {drop_ogg_path: canonical_ogg_path})
OGG_DEDUP_SPECS: dict[str, tuple[str, str, dict[str, str], dict[str, str]]] = {
    "Cataclysm-Suite-26.4.jar": (
        "assets/cataclysm/sounds.json",
        "cataclysm",
        {"cataclysm:entity/ignis_poke": "cataclysm:entity/attack_swing"},
        {"assets/cataclysm/sounds/entity/ignis_poke.ogg": "assets/cataclysm/sounds/entity/attack_swing.ogg"},
    ),
    "mowziesmobs-26.4-1.8.2.jar": (
        "assets/mowziesmobs/sounds.json",
        "mowziesmobs",
        {"mowziesmobs:effects/geomancy/rumble_2": "mowziesmobs:effects/geomancy/rumble_1"},
        {"assets/mowziesmobs/sounds/effects/geomancy/rumble_2.ogg": "assets/mowziesmobs/sounds/effects/geomancy/rumble_1.ogg"},
    ),
    "friendsandfoes-neoforge-5.0.7+mc26.4.jar": (
        "assets/friendsandfoes/sounds.json",
        "friendsandfoes",
        {
            "friendsandfoes:entity/glare/shake1": "friendsandfoes:entity/glare/rustle1",
            "friendsandfoes:entity/glare/shake2": "friendsandfoes:entity/glare/rustle2",
            "friendsandfoes:entity/glare/shake3": "friendsandfoes:entity/glare/rustle3",
            "friendsandfoes:entity/tuff_golem/wake": "friendsandfoes:entity/tuff_golem/sleep",
        },
        {
            "assets/friendsandfoes/sounds/entity/glare/shake1.ogg": "assets/friendsandfoes/sounds/entity/glare/rustle1.ogg",
            "assets/friendsandfoes/sounds/entity/glare/shake2.ogg": "assets/friendsandfoes/sounds/entity/glare/rustle2.ogg",
            "assets/friendsandfoes/sounds/entity/glare/shake3.ogg": "assets/friendsandfoes/sounds/entity/glare/rustle3.ogg",
            "assets/friendsandfoes/sounds/entity/tuff_golem/wake.ogg": "assets/friendsandfoes/sounds/entity/tuff_golem/sleep.ogg",
        },
    ),
    "IronsSpellbooks-Suite-26.4.jar": (
        "assets/irons_spellbooks/sounds.json",
        "irons_spellbooks",
        {},
        {
            "assets/irons_spellbooks/sounds/spider_bite_01.ogg": "assets/irons_spellbooks/sounds/bite_01.ogg",
            "assets/irons_spellbooks/sounds/fire_boss_spawn.ogg": "assets/irons_spellbooks/sounds/fire_boss/fire_boss_summon_scythe.ogg",
        },
    ),
}

STREAM_SPECS: dict[str, tuple[str, tuple[str, ...]]] = {
    "Cataclysm-Suite-26.4.jar": ("assets/cataclysm/sounds.json", CATACLYSM_STREAM_EVENTS),
    "mowziesmobs-26.4-1.8.2.jar": ("assets/mowziesmobs/sounds.json", MOWZIES_STREAM_EVENTS),
    "ArsNouveau-Suite-26.4.jar": ("assets/ars_nouveau/sounds.json", AN_STREAM_EVENTS),
    "ForbiddenArcanus-Suite-26.4.jar": ("assets/forbidden_arcanus/sounds.json", FA_STREAM_EVENTS),
    "IronsSpellbooks-Suite-26.4.jar": ("assets/irons_spellbooks/sounds.json", ISS_STREAM_EVENTS),
}

NEXUS_TOWER_PROC = "data/ars_additions/worldgen/processor_list/nexus_tower.json"
NOURISHED_DUP_ICON = "assets/marieslib/textures/marieslib_icon.png"
NOURISHED_ROOT_ICON = "marieslib_icon.png"

HEXEREI_SYSOUT_CLASSES = (
    "net/joefoxe/hexerei/container/BroomContainer.class",
    "net/joefoxe/hexerei/container/CofferContainer.class",
    "net/joefoxe/hexerei/container/CrowContainer.class",
    "net/joefoxe/hexerei/container/DipperContainer.class",
    "net/joefoxe/hexerei/container/HerbJarContainer.class",
    "net/joefoxe/hexerei/container/ItemStackContainer.class",
    "net/joefoxe/hexerei/container/MixingCauldronContainer.class",
    "net/joefoxe/hexerei/container/OwlContainer.class",
    "net/joefoxe/hexerei/container/PestleAndMortarContainer.class",
    "net/joefoxe/hexerei/item/custom/CourierPackageItem$PackageInvWrapper.class",
)

ASM_CLASSES: dict[str, list[tuple[str, str]]] = {
    "IceAndFire-Suite-26.4.jar": [
        ("iaf_deathworm", "com/github/alexthe666/iceandfire/entity/EntityDeathWorm.class"),
    ],
    "Cataclysm-Suite-26.4.jar": [
        ("cat_deepling", "com/github/L_Ender/cataclysm/entity/Deepling/AbstractDeepling.class"),
    ],
    "IronsSpellbooks-Suite-26.4.jar": [
        ("strip_println_concat", "io/redspace/ironsspellbooks/gui/scroll_forge/ScrollForgeMenu.class"),
    ],
    "ArsNouveau-Suite-26.4.jar": [
        ("an_scryer", "com/hollingsworth/arsnouveau/common/block/tile/ScryerPlanariumTile.class"),
        ("an_particle_prop", "com/hollingsworth/arsnouveau/api/particle/configurations/properties/ParticleTypeProperty.class"),
    ],
    "hexerei-26.4.jar": [("strip_println_concat", c) for c in HEXEREI_SYSOUT_CLASSES],
    "ForbiddenArcanus-Suite-26.4.jar": [
        ("fa_qi_enum", "com/stal111/forbidden_arcanus/common/block/entity/QuantumInjectorBlockEntity.class"),
    ],
}

TARGET_JARS = (
    "IceAndFire-Suite-26.4.jar",
    "Cataclysm-Suite-26.4.jar",
    "mowziesmobs-26.4-1.8.2.jar",
    "IronsSpellbooks-Suite-26.4.jar",
    "ArsNouveau-Suite-26.4.jar",
    "hexerei-26.4.jar",
    "ForbiddenArcanus-Suite-26.4.jar",
    "friendsandfoes-neoforge-5.0.7+mc26.4.jar",
    "Nourished-Suite-26.4.jar",
)

JAVA_TRANSFORMER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class S70Opt3Transformer {
    private static final String MARKER = "oalgo$s70Opt3Patched";
    private static final int ACC_PSF = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC;
    private static final int ACC_PTS = Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC;
    private static final int ACC_PS  = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
    private static final int ACC_PSTS = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC;

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        byte[] raw = Files.readAllBytes(Path.of(args[1]));
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        // HARD INVARIANT: read flag 0 (NO EXPAND_FRAMES)
        cr.accept(cn, 0);

        if (hasField(cn, MARKER)) {
            Files.write(Path.of(args[2]), raw);
            System.out.println("ALREADY_PATCHED " + cn.name);
            return;
        }

        int edits;
        switch (mode) {
            case "iaf_deathworm":
                edits = patchDeathWorm(cn);
                break;
            case "cat_deepling":
                edits = patchAbstractDeepling(cn);
                break;
            case "strip_println_concat":
                edits = stripPrintlnConcat(cn);
                break;
            case "an_scryer":
                edits = patchScryerPlanarium(cn);
                break;
            case "an_particle_prop":
                edits = patchParticleTypeProperty(cn);
                break;
            case "fa_qi_enum":
                edits = patchQuantumInjectorEnum(cn);
                break;
            default:
                throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        if (edits <= 0) {
            throw new IllegalStateException("Zero edits matched for mode=" + mode + " in " + cn.name);
        }

        cn.fields.add(new FieldNode(ACC_PSF, MARKER, "Z", null, 1));

        // HARD INVARIANT: ClassWriter(cr, COMPUTE_MAXS) ONLY — NEVER COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // Verify classfile major <= 69 (Java 25)
        int major = ((out[6] & 0xFF) << 8) | (out[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException("Class major " + major + " > 69 for " + cn.name);
        }

        // Verify with CheckClassAdapter + Analyzer(BasicVerifier)
        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(new ClassReader(out), false, new PrintWriter(sw));
        ClassNode vn = new ClassNode(Opcodes.ASM9);
        new ClassReader(out).accept(vn, 0);
        for (MethodNode mn : vn.methods) {
            if (mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> an = new Analyzer<>(new BasicVerifier());
            an.analyze(vn.name, mn);
        }

        // Verify zero duplicate (name, desc) fields/methods
        Set<String> seenF = new HashSet<>();
        for (FieldNode fn : vn.fields) {
            if (!seenF.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field " + fn.name + fn.desc + " in " + cn.name);
            }
        }
        Set<String> seenM = new HashSet<>();
        for (MethodNode mn : vn.methods) {
            if (!seenM.add(mn.name + ":" + mn.desc)) {
                throw new IllegalStateException("Duplicate method " + mn.name + mn.desc + " in " + cn.name);
            }
        }

        Files.write(Path.of(args[2]), out);
        System.out.println("PATCHED " + cn.name + " mode=" + mode + " edits=" + edits + " bytes=" + raw.length + "->" + out.length);
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return true;
        }
        return false;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && (n.getOpcode() == -1)) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode nextNonLine(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && n instanceof LineNumberNode) {
            n = n.getNext();
        }
        return n;
    }

    private static boolean isSysOut(AbstractInsnNode n) {
        if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC) {
            return fi.owner.equals("java/lang/System")
                && fi.name.equals("out")
                && fi.desc.equals("Ljava/io/PrintStream;");
        }
        return false;
    }

    private static boolean isPrintln(AbstractInsnNode n, String desc) {
        if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL) {
            return mi.owner.equals("java/io/PrintStream")
                && mi.name.equals("println")
                && mi.desc.equals(desc);
        }
        return false;
    }

    // 1. IceAndFire EntityDeathWorm: guard unconditional tick() refreshDimensions()
    private static int patchDeathWorm(ClassNode cn) {
        String owner = cn.name;
        String lastScale = "oalgo$lastScale";
        String helper = "oalgo$maybeRefreshDimensions";
        String helperDesc = "(L" + owner + ";)V";

        if (!hasField(cn, lastScale)) {
            cn.fields.add(new FieldNode(ACC_PTS, lastScale, "F", null, null));
        }
        int edits = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("tick") && mn.desc.equals("()V")) {
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && mi.owner.equals(owner)
                            && mi.name.equals("refreshDimensions")
                            && mi.desc.equals("()V")) {
                        mn.instructions.set(insn, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, helper, helperDesc, false));
                        edits++;
                    }
                }
            }
        }
        if (edits > 0 && !hasMethod(cn, helper, helperDesc)) {
            MethodNode hm = new MethodNode(ACC_PS, helper, helperDesc, null, null);
            InsnList il = hm.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "getDeathwormScale", "()F", false));
            il.add(new VarInsnNode(Opcodes.FSTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, lastScale, "F"));
            il.add(new VarInsnNode(Opcodes.FLOAD, 1));
            il.add(new InsnNode(Opcodes.FCMPL));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.FLOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, lastScale, "F"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "refreshDimensions", "()V", false));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[] { Opcodes.FLOAT }, 0, null));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(hm);
        }
        return edits;
    }

    // 2. Cataclysm AbstractDeepling.tick(): skip refreshDimensions() when swim flag unchanged
    private static int patchAbstractDeepling(ClassNode cn) {
        String owner = cn.name;
        int edits = 0;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals("tick") || !mn.desc.equals("()V")) continue;
            // Collect matching patterns:
            //   ALOAD 0; getDeeplingSwim()Z; IFNE/IFEQ lSkip; ALOAD 0; ICONST_1/0; setDeeplingSwim(Z)V;
            //   lSkip: ... ALOAD 0; refreshDimensions()V; [GOTO lEnd | lEnd]
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (!(insn instanceof MethodInsnNode mi)
                        || mi.getOpcode() != Opcodes.INVOKEVIRTUAL
                        || !mi.owner.equals(owner)
                        || !mi.name.equals("getDeeplingSwim")
                        || !mi.desc.equals("()Z")) {
                    continue;
                }
                AbstractInsnNode jNode = nextReal(mi);
                if (!(jNode instanceof JumpInsnNode jmp)
                        || (jmp.getOpcode() != Opcodes.IFNE && jmp.getOpcode() != Opcodes.IFEQ)) {
                    continue;
                }
                LabelNode lSkip = jmp.label;
                AbstractInsnNode s0 = nextReal(lSkip);
                if (!(s0 instanceof VarInsnNode v0) || v0.getOpcode() != Opcodes.ALOAD || v0.var != 0) {
                    continue;
                }
                AbstractInsnNode s1 = nextReal(s0);
                if (!(s1 instanceof MethodInsnNode ref)
                        || ref.getOpcode() != Opcodes.INVOKEVIRTUAL
                        || !ref.owner.equals(owner)
                        || !ref.name.equals("refreshDimensions")
                        || !ref.desc.equals("()V")) {
                    continue;
                }
                AbstractInsnNode afterReal = nextReal(ref);
                LabelNode lEnd = null;
                if (afterReal instanceof JumpInsnNode g && g.getOpcode() == Opcodes.GOTO) {
                    lEnd = g.label;
                } else {
                    for (AbstractInsnNode k = ref.getNext(); k != null && k.getOpcode() == -1; k = k.getNext()) {
                        if (k instanceof LabelNode ln) {
                            lEnd = ln;
                            break;
                        }
                    }
                }
                if (lEnd != null) {
                    // Verify lEnd is already a branch target (has a FrameNode)
                    boolean hasFrame = false;
                    for (AbstractInsnNode k = lEnd.getNext(); k != null && k.getOpcode() == -1; k = k.getNext()) {
                        if (k instanceof FrameNode) {
                            hasFrame = true;
                            break;
                        }
                    }
                    if (!hasFrame) {
                        throw new IllegalStateException("Expected existing FrameNode at post-refresh label in " + owner);
                    }
                    jmp.label = lEnd;
                    edits++;
                }
            }
        }
        return edits;
    }

    // 3. Remove pure debug: GETSTATIC System.out; ILOAD idx; INVOKEDYNAMIC makeConcatWithConstants; INVOKEVIRTUAL println(String)V
    private static int stripPrintlnConcat(ClassNode cn) {
        int edits = 0;
        for (MethodNode mn : cn.methods) {
            List<AbstractInsnNode[]> toRemove = new ArrayList<>();
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (!isSysOut(insn)) continue;
                AbstractInsnNode n1 = insn.getNext();
                if (!(n1 instanceof VarInsnNode vi) || vi.getOpcode() != Opcodes.ILOAD) continue;
                AbstractInsnNode n2 = n1.getNext();
                if (!(n2 instanceof InvokeDynamicInsnNode indy) || !indy.name.equals("makeConcatWithConstants")) continue;
                AbstractInsnNode n3 = n2.getNext();
                if (!isPrintln(n3, "(Ljava/lang/String;)V")) continue;
                toRemove.add(new AbstractInsnNode[] { insn, n1, n2, n3 });
            }
            for (AbstractInsnNode[] seq : toRemove) {
                for (AbstractInsnNode x : seq) {
                    mn.instructions.remove(x);
                }
                edits++;
            }
        }
        return edits;
    }

    // 4. ArsNouveau ScryerPlanariumTile: GETSTATIC System.out; ALOAD 3; INVOKEVIRTUAL println(Object)V
    private static int patchScryerPlanarium(ClassNode cn) {
        int edits = 0;
        for (MethodNode mn : cn.methods) {
            List<AbstractInsnNode[]> toRemove = new ArrayList<>();
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (!isSysOut(insn)) continue;
                AbstractInsnNode n1 = insn.getNext();
                if (!(n1 instanceof VarInsnNode vi) || vi.getOpcode() != Opcodes.ALOAD) continue;
                AbstractInsnNode n2 = n1.getNext();
                if (!isPrintln(n2, "(Ljava/lang/Object;)V")) continue;
                toRemove.add(new AbstractInsnNode[] { insn, n1, n2 });
            }
            for (AbstractInsnNode[] seq : toRemove) {
                for (AbstractInsnNode x : seq) {
                    mn.instructions.remove(x);
                }
                edits++;
            }
        }
        return edits;
    }

    // 5. ArsNouveau ParticleTypeProperty: strip both debug println sequences inside null-data branch
    private static int patchParticleTypeProperty(ClassNode cn) {
        int edits = 0;
        for (MethodNode mn : cn.methods) {
            List<AbstractInsnNode[]> toRemove = new ArrayList<>();
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (!isSysOut(insn)) continue;
                AbstractInsnNode n1 = insn.getNext();
                AbstractInsnNode n2 = n1 != null ? n1.getNext() : null;
                AbstractInsnNode n3 = n2 != null ? n2.getNext() : null;
                AbstractInsnNode n4 = n3 != null ? n3.getNext() : null;
                if (n1 instanceof VarInsnNode vi1 && vi1.getOpcode() == Opcodes.ALOAD
                        && n2 instanceof MethodInsnNode mi2 && mi2.owner.equals("java/lang/String") && mi2.name.equals("valueOf")
                        && n3 instanceof InvokeDynamicInsnNode id3 && id3.name.equals("makeConcatWithConstants")
                        && isPrintln(n4, "(Ljava/lang/String;)V")) {
                    toRemove.add(new AbstractInsnNode[] { insn, n1, n2, n3, n4 });
                } else if (n1 instanceof FieldInsnNode fi1 && fi1.getOpcode() == Opcodes.GETSTATIC
                        && fi1.name.equals("PARTICLE_TYPE")
                        && n2 instanceof VarInsnNode vi2 && vi2.getOpcode() == Opcodes.ALOAD
                        && n3 instanceof MethodInsnNode mi3 && mi3.name.equals("getKey")
                        && isPrintln(n4, "(Ljava/lang/Object;)V")) {
                    toRemove.add(new AbstractInsnNode[] { insn, n1, n2, n3, n4 });
                }
            }
            for (AbstractInsnNode[] seq : toRemove) {
                for (AbstractInsnNode x : seq) {
                    mn.instructions.remove(x);
                }
                edits++;
            }
        }
        return edits;
    }

    // 6. ForbiddenArcanus QuantumInjectorBlockEntity: lazy-cache EssenceType.values()
    private static int patchQuantumInjectorEnum(ClassNode cn) {
        String owner = cn.name;
        String enumCls = "com/stal111/forbidden_arcanus/common/essence/EssenceType";
        String arrDesc = "[L" + enumCls + ";";
        String fieldName = "$s70$laz$essenceTypes";
        String helperName = "$s70$get$essenceTypes";
        String helperDesc = "()" + arrDesc;
        int edits = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.name.startsWith("$j25$get$") || mn.name.startsWith("$s70$get$")) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals(enumCls)
                        && mi.name.equals("values")
                        && mi.desc.equals(helperDesc)) {
                    mn.instructions.set(insn, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, helperName, helperDesc, false));
                    edits++;
                }
            }
        }
        if (edits > 0) {
            if (!hasField(cn, fieldName)) {
                cn.fields.add(new FieldNode(ACC_PSTS, fieldName, arrDesc, null, null));
            }
            if (!hasMethod(cn, helperName, helperDesc)) {
                MethodNode hm = new MethodNode(ACC_PS, helperName, helperDesc, null, null);
                InsnList il = hm.instructions;
                LabelNode lRet = new LabelNode();
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, fieldName, arrDesc));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, enumCls, "values", helperDesc, false));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, fieldName, arrDesc));
                il.add(lRet);
                il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[] { arrDesc }));
                il.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(hm);
            }
        }
        return edits;
    }
}
"""


def _check_sounds_json(
    sj: dict[str, Any],
    ns: str,
    stream_events: tuple[str, ...],
    remap: dict[str, str],
) -> tuple[bool, list[str], bytes]:
    changed = False
    issues: list[str] = []
    stream_set = set(stream_events)

    for ev, body in sj.items():
        if not isinstance(body, dict):
            continue
        sounds = body.get("sounds")
        if not isinstance(sounds, list):
            continue
        new_sounds = []
        ev_changed = False
        for se in sounds:
            if isinstance(se, str):
                sname = se
                fq = sname if ":" in sname else f"{ns}:{sname}"
                if fq in remap:
                    sname = remap[fq]
                    issues.append(f"remap:{ev}:{fq}->{sname}")
                    ev_changed = True
                if ev in stream_set:
                    issues.append(f"stream:{ev}")
                    new_sounds.append({"name": sname, "stream": True})
                    ev_changed = True
                else:
                    new_sounds.append(sname)
            elif isinstance(se, dict):
                se_copy = dict(se)
                sname = se_copy.get("name", "")
                fq = sname if ":" in sname else f"{ns}:{sname}"
                if fq in remap:
                    se_copy["name"] = remap[fq]
                    issues.append(f"remap:{ev}:{fq}->{remap[fq]}")
                    ev_changed = True
                if ev in stream_set and not se_copy.get("stream", False):
                    se_copy["stream"] = True
                    issues.append(f"stream:{ev}")
                    ev_changed = True
                new_sounds.append(se_copy)
            else:
                new_sounds.append(se)
        if ev_changed:
            body["sounds"] = new_sounds
            changed = True

    out = json.dumps(sj, indent=2, ensure_ascii=False).encode("utf-8") + b"\n"
    return changed, issues, out


def _dedup_nexus_tower(raw: bytes) -> tuple[bool, int, int, bytes]:
    data = json.loads(raw.decode("utf-8"))
    before = 0
    after = 0
    changed = False
    for proc in data.get("processors", []):
        if proc.get("processor_type") == "minecraft:rule":
            rules = proc.get("rules", [])
            before += len(rules)
            seen: set[str] = set()
            deduped = []
            for r in rules:
                rk = json.dumps(r, sort_keys=True)
                if rk in seen:
                    changed = True
                    continue
                seen.add(rk)
                deduped.append(r)
            proc["rules"] = deduped
            after += len(deduped)
    out = json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8") + b"\n"
    return changed, before, after, out


def _sounds_json_contains_id(sj_bytes_list: list[bytes], ogg_path: str) -> bool:
    # assets/<ns>/sounds/<rel>.ogg -> <rel>
    parts = ogg_path.split("/", 3)
    if len(parts) < 4:
        return True
    rel = parts[3][:-4]
    ns = parts[1]
    needle1 = f'"{ns}:{rel}"'.encode("utf-8")
    needle2 = f'"{rel}"'.encode("utf-8")
    for raw in sj_bytes_list:
        if needle1 in raw or needle2 in raw:
            return True
    return False


def _inspect_jar(jar_path: Path) -> tuple[list[str], dict[str, bytes], set[str]]:
    """Return (issues, non_asm_replacements, drops)."""
    jname = jar_path.name
    issues: list[str] = []
    replacements: dict[str, bytes] = {}
    drops: set[str] = set()

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        # 1. ASM class checks
        for _mode, cls in ASM_CLASSES.get(jname, []):
            if cls not in names:
                issues.append(f"MISSING_CLASS:{cls}")
            elif MARKER_BYTES not in zf.read(cls):
                issues.append(f"UNPATCHED_CLASS:{cls}")

        # 2. sounds.json (stream + OGG remap)
        sfn = None
        ns = ""
        stream_events: tuple[str, ...] = ()
        remap: dict[str, str] = {}
        drop_map: dict[str, str] = {}
        if jname in STREAM_SPECS:
            sfn, stream_events = STREAM_SPECS[jname]
            ns = sfn.split("/")[1]
        if jname in OGG_DEDUP_SPECS:
            d_sfn, d_ns, remap, drop_map = OGG_DEDUP_SPECS[jname]
            sfn = d_sfn
            ns = d_ns

        updated_sj_bytes: bytes | None = None
        if sfn and sfn in names:
            sj = json.loads(zf.read(sfn).decode("utf-8"))
            ch, s_issues, out_sj = _check_sounds_json(sj, ns, stream_events, remap)
            if ch:
                issues.append(f"SOUNDS_JSON:{len(s_issues)}_edits")
                replacements[sfn] = out_sj
                updated_sj_bytes = out_sj
            else:
                updated_sj_bytes = zf.read(sfn)

        # 3. Verify SHA-1 & zero remaining sounds.json refs before dropping duplicate OGGs
        if drop_map:
            sj_list = [updated_sj_bytes] if updated_sj_bytes else []
            for dup_p, canon_p in drop_map.items():
                if dup_p in names:
                    if canon_p not in names:
                        raise RuntimeError(f"{jname}: canonical OGG missing: {canon_p}")
                    h_dup = hashlib.sha1(zf.read(dup_p)).hexdigest()
                    h_can = hashlib.sha1(zf.read(canon_p)).hexdigest()
                    if h_dup != h_can:
                        raise RuntimeError(f"{jname}: OGG SHA-1 mismatch {dup_p} != {canon_p}")
                    if _sounds_json_contains_id(sj_list, dup_p):
                        raise RuntimeError(f"{jname}: duplicate OGG still referenced in sounds.json: {dup_p}")
                    issues.append(f"DROP_DUP_OGG:{dup_p}")
                    drops.add(dup_p)

        # 4. ArsNouveau nexus_tower.json duplicate rule
        if jname == "ArsNouveau-Suite-26.4.jar" and NEXUS_TOWER_PROC in names:
            ch, b, a, out_nt = _dedup_nexus_tower(zf.read(NEXUS_TOWER_PROC))
            if ch:
                issues.append(f"PROC_DEDUP:{b}->{a}")
                replacements[NEXUS_TOWER_PROC] = out_nt

        # 5. Nourished duplicate unreferenced marieslib_icon.png
        if jname == "Nourished-Suite-26.4.jar" and NOURISHED_DUP_ICON in names:
            if NOURISHED_ROOT_ICON not in names:
                raise RuntimeError("Nourished root marieslib_icon.png missing")
            h1 = hashlib.sha1(zf.read(NOURISHED_DUP_ICON)).hexdigest()
            h2 = hashlib.sha1(zf.read(NOURISHED_ROOT_ICON)).hexdigest()
            if h1 != h2:
                raise RuntimeError("Nourished marieslib_icon.png SHA-1 mismatch")
            issues.append(f"DROP_DUP_PNG:{NOURISHED_DUP_ICON}")
            drops.add(NOURISHED_DUP_ICON)

    return issues, replacements, drops


def _compile_transformer(tdir: Path, asm_cp: str) -> tuple[str, str]:
    javac_exe, java_exe = find_java_tools()
    src = tdir / "S70Opt3Transformer.java"
    src.write_text(JAVA_TRANSFORMER, encoding="utf-8")
    res = subprocess.run(
        [javac_exe, "-cp", asm_cp, "-d", str(tdir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return java_exe, f"{tdir}{os.pathsep}{asm_cp}"


def _apply_jar(jar_path: Path, java_exe: str, cp: str, tdir: Path) -> bool:
    issues, replacements, drops = _inspect_jar(jar_path)
    if not issues:
        return False

    jname = jar_path.name
    with zipfile.ZipFile(jar_path, "r") as zin:
        names = set(zin.namelist())
        for mode, cls in ASM_CLASSES.get(jname, []):
            if cls not in names:
                raise FileNotFoundError(f"{jname}: missing class {cls}")
            raw = zin.read(cls)
            if MARKER_BYTES in raw:
                continue
            in_f = tdir / "in.class"
            out_f = tdir / "out.class"
            in_f.write_bytes(raw)
            res = subprocess.run(
                [java_exe, "-cp", cp, "S70Opt3Transformer", mode, str(in_f), str(out_f)],
                capture_output=True,
                text=True,
            )
            if res.returncode != 0:
                raise RuntimeError(
                    f"Transform failed {jname}::{cls} ({mode})\nSTDOUT:{res.stdout}\nSTDERR:{res.stderr}"
                )
            print(f"  [{jname}] {res.stdout.strip()}")
            replacements[cls] = out_f.read_bytes()

    if not replacements and not drops:
        return False

    before_size = jar_path.stat().st_size
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_s70_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for info in zin.infolist():
                fn = info.filename
                if is_signature_entry(fn) or fn in drops:
                    continue
                data = replacements.get(fn)
                if data is None:
                    data = zin.read(fn)
                out_zi = zipfile.ZipInfo(fn, date_time=info.date_time)
                out_zi.external_attr = info.external_attr
                out_zi.internal_attr = info.internal_attr
                out_zi.create_system = info.create_system
                out_zi.comment = info.comment
                out_zi.extra = b""
                fn_low = fn.lower()
                if (
                    info.is_dir()
                    or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar"))
                    or info.compress_type == zipfile.ZIP_STORED
                ):
                    out_zi.compress_type = zipfile.ZIP_STORED
                    out_zi.file_size = len(data)
                    out_zi.compress_size = len(data)
                    out_zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(out_zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_zi, data, compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
        after_size = jar_path.stat().st_size
        print(
            f"APPLIED {jname}: replaced={len(replacements)} dropped={len(drops)} "
            f"size={before_size}->{after_size} ({after_size - before_size:+d} B)"
        )
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink()
        raise
    return True


def _collect_jars(mods_dir: Path | None, targets: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    if mods_dir is not None:
        for jn in TARGET_JARS:
            p = mods_dir / jn
            if p.is_file() and p.resolve() not in seen:
                seen.add(p.resolve())
                found.append(p)
    for t in targets:
        p = Path(t)
        if p.is_dir():
            for jn in TARGET_JARS:
                jp = p / jn
                if jp.is_file() and jp.resolve() not in seen:
                    seen.add(jp.resolve())
                    found.append(jp)
        elif p.is_file() and p.name in TARGET_JARS and p.resolve() not in seen:
            seen.add(p.resolve())
            found.append(p)
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description="s70-opt-3 additive optimization patcher.")
    parser.add_argument("--mods", type=Path, default=None, help="Directory containing target JARs")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Read-only check (exit 0 iff patched)")
    mode.add_argument("--apply", action="store_true", help="Apply idempotently in place")
    parser.add_argument("--asm-dir", type=Path, default=None, help="Optional OW2 ASM 9 JAR dir")
    parser.add_argument("targets", nargs="*", help="Optional explicit JAR(s) or dir(s)")
    args = parser.parse_args()

    jars = _collect_jars(args.mods, args.targets)
    if not jars:
        print("ERROR: no matching target JARs found", file=sys.stderr)
        return 2

    if args.check:
        all_ok = True
        for jp in jars:
            issues, _, _ = _inspect_jar(jp)
            if issues:
                print(f"MISSING {jp.name}: {len(issues)} issue(s) [{', '.join(issues[:5])}]")
                all_ok = False
            else:
                print(f"OK {jp.name}")
        return 0 if all_ok else 1

    asm_cp = find_asm_classpath(args.asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_s70_opt3_") as td:
        tdir = Path(td)
        java_exe, cp = _compile_transformer(tdir, asm_cp)
        for jp in jars:
            changed = _apply_jar(jp, java_exe, cp, tdir)
            if not changed:
                print(f"ALREADY_APPLIED {jp.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
