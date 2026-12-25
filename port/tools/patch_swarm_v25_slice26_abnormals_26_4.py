#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + JSON patcher for Abnormals-Suite-26.4.jar.

Fixes (Wave 3 Slice 26):
  1. Eliminates 4/9 pack-wide CommonHooks foreign-entity SynchedEntityData warnings
     (BeeMixin, EndermiteMixin, SilverfishMixin, SquidMixin):
     Zero client callers read fromBottle()/fromBucket(); replaces static
     EntityDataAccessor<Boolean> + SynchedEntityData.defineId(...) with @Unique
     instance boolean fields (`oalgo$fromBottle` / `oalgo$fromBucket`), dropping
     the foreign defineSynchedData hooks cleanly.
  2. Fixes EndermiteMixin wiping vanilla Endermite.life ("Lifetime") save/load:
     Converts plain addAdditionalSaveData(ValueOutput) and
     readAdditionalSaveData(ValueInput) overrides (which called super.* and
     bypassed Endermite's own Lifetime persistence) into @Inject(at=@At("TAIL"))
     methods with CallbackInfo.
  3. Fixes 6 eager Optional.orElse(super.mobInteract(player, hand)) calls
     (BucketableWaterAnimal, BeeMixin, EndermiteMixin, SilverfishMixin, Pike,
     SquidMixin) by branching on Optional.isPresent() so super.mobInteract only
     runs when pickup did not occur.
  4. Fixes 2 org.apache.commons.compress NCDFE crashes:
     - AtmosphericTemplatePools -> com.google.common.collect.Lists.newArrayList
     - ModdedBiomeSlice -> com.google.common.collect.Sets.newHashSet
  5. Removes TetraBucketItem.TYPE_CACHE cross-world static Holder<TetraVariant>
     cache leak by invoking the lookup helper directly on hover.
  6. Fixes broken assets:
     - assets/neapolitan/models/block/adzuki_soil.json (removed parent
       block/cube_top -> minecraft:block/cube_bottom_top with bottom dirt)
     - assets/upgrade_aquatic/particles/sonar.json (nonexistent sonar_1..8 ->
       actual 16x16 upgrade_aquatic:sonar sprite)
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Abnormals-Suite-26.4.jar")

CLASS_TARGETS = [
    "com/teamabnormals/buzzier_bees/core/mixin/BeeMixin.class",
    "com/teamabnormals/buzzier_bees/core/mixin/EndermiteMixin.class",
    "com/teamabnormals/buzzier_bees/core/mixin/SilverfishMixin.class",
    "com/teamabnormals/upgrade_aquatic/core/mixin/SquidMixin.class",
    "com/teamabnormals/blueprint/common/entity/BucketableWaterAnimal.class",
    "com/teamabnormals/upgrade_aquatic/common/entity/animal/Pike.class",
    "com/teamabnormals/atmospheric/core/registry/datapack/AtmosphericTemplatePools.class",
    "com/teamabnormals/blueprint/common/world/modification/ModdedBiomeSlice.class",
    "com/teamabnormals/atmospheric/common/item/TetraBucketItem.class",
]

ASSET_ADZUKI = "assets/neapolitan/models/block/adzuki_soil.json"
ASSET_SONAR = "assets/upgrade_aquatic/particles/sonar.json"

ADZUKI_FIXED = json.dumps(
    {
        "parent": "minecraft:block/cube_bottom_top",
        "textures": {
            "top": "neapolitan:block/adzuki_soil",
            "bottom": "minecraft:block/dirt",
            "side": "minecraft:block/dirt",
        },
    },
    indent=2,
) + "\n"

SONAR_FIXED = json.dumps({"textures": ["upgrade_aquatic:sonar"]}, indent=2) + "\n"

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSlice26Abnormals {
    static final String UNIQUE = "Lorg/spongepowered/asm/mixin/Unique;";
    static final String INJECT = "Lorg/spongepowered/asm/mixin/injection/Inject;";
    static final String AT = "Lorg/spongepowered/asm/mixin/injection/At;";
    static final String CALLBACK = "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;";
    static final String VALUE_OUT = "net/minecraft/world/level/storage/ValueOutput";
    static final String VALUE_IN = "net/minecraft/world/level/storage/ValueInput";
    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String HAND = "net/minecraft/world/InteractionHand";
    static final String IR = "net/minecraft/world/InteractionResult";
    static final String MOB_INTERACT_DESC = "(L" + PLAYER + ";L" + HAND + ";)L" + IR + ";";

    static int pending = 0;
    static int already = 0;

    static byte[] read(Path work, int idx) throws Exception {
        return Files.readAllBytes(work.resolve("in_" + idx + ".class"));
    }

    static byte[] verifyAndWrite(Path work, int idx, ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : vcn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            new Analyzer<>(new BasicVerifier()).analyze(vcn.name, m);
        }
        Files.write(work.resolve("out_" + idx + ".class"), out);
        return out;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name)) return true;
        }
        return false;
    }

    static boolean hasAnnotation(List<AnnotationNode> anns, String desc) {
        if (anns == null) return false;
        for (AnnotationNode a : anns) {
            if (desc.equals(a.desc)) return true;
        }
        return false;
    }

    static void addUniqueBoolField(ClassNode cn, String fieldName) {
        FieldNode fn = new FieldNode(Opcodes.ACC_PRIVATE, fieldName, "Z", null, null);
        fn.visibleAnnotations = new ArrayList<>();
        fn.visibleAnnotations.add(new AnnotationNode(UNIQUE));
        cn.fields.add(fn);
    }

    static void rewriteBoolGetter(MethodNode mn, String owner, String fieldName) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, owner, fieldName, "Z"));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
    }

    static void rewriteBoolSetter(MethodNode mn, String owner, String fieldName) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, fieldName, "Z"));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
    }

    static boolean patchLazyOrElseSafe(ClassNode cn, boolean checkOnly) {
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("mobInteract") && m.desc.equals(MOB_INTERACT_DESC)) {
                mn = m;
                break;
            }
        }
        if (mn == null) throw new IllegalStateException("Missing mobInteract in " + cn.name);

        MethodInsnNode orElse = null;
        MethodInsnNode superCall = null;
        MethodInsnNode pickupCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKESTATIC
                        && ("bottleMobPickup".equals(mi.name) || "bucketMobPickup".equals(mi.name))) {
                    pickupCall = mi;
                } else if (mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && "mobInteract".equals(mi.name)
                        && MOB_INTERACT_DESC.equals(mi.desc)) {
                    superCall = mi;
                } else if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && "java/util/Optional".equals(mi.owner)
                        && "orElse".equals(mi.name)
                        && "(Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                    orElse = mi;
                }
            }
        }
        if (orElse == null) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && "java/util/Optional".equals(mi.owner)
                        && "isPresent".equals(mi.name)) {
                    already++;
                    return false;
                }
            }
            throw new IllegalStateException("Unexpected mobInteract shape in " + cn.name);
        }
        if (pickupCall == null || superCall == null) {
            throw new IllegalStateException("Missing pickup/superCall in " + cn.name);
        }
        pending++;
        if (checkOnly) return false;

        int pOpcode = pickupCall.getOpcode();
        String pOwner = pickupCall.owner;
        String pName = pickupCall.name;
        String pDesc = pickupCall.desc;
        boolean pItf = pickupCall.itf;
        String sOwner = superCall.owner;
        int optLocal = 3;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        LabelNode fallback = new LabelNode();
        InsnList ins = mn.instructions;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(pOpcode, pOwner, pName, pDesc, pItf));
        ins.add(new VarInsnNode(Opcodes.ASTORE, optLocal));
        ins.add(new VarInsnNode(Opcodes.ALOAD, optLocal));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, fallback));
        ins.add(new VarInsnNode(Opcodes.ALOAD, optLocal));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, IR));
        ins.add(new InsnNode(Opcodes.ARETURN));
        ins.add(fallback);
        ins.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, PLAYER, HAND, "java/util/Optional"}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, sOwner, "mobInteract", MOB_INTERACT_DESC, false));
        ins.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    static boolean patchForeignSyncedData(ClassNode cn, String oldField, String newField,
                                          String getterName, String setterName,
                                          boolean isEndermite, boolean checkOnly) {
        boolean changed = false;
        if (hasField(cn, oldField)) {
            pending++;
            changed = true;
            if (!checkOnly) {
                cn.fields.removeIf(f -> f.name.equals(oldField));
                addUniqueBoolField(cn, newField);
                // Remove <clinit> if it only initializes oldField
                MethodNode clinit = null;
                for (MethodNode m : cn.methods) {
                    if (m.name.equals("<clinit>")) {
                        clinit = m;
                        break;
                    }
                }
                if (clinit != null) {
                    int putstaticCount = 0;
                    boolean touchesOld = false;
                    for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC) {
                            putstaticCount++;
                            if (fi.name.equals(oldField)) touchesOld = true;
                        }
                    }
                    if (!touchesOld || putstaticCount != 1) {
                        throw new IllegalStateException("Unexpected <clinit> in " + cn.name + " count=" + putstaticCount);
                    }
                    cn.methods.remove(clinit);
                }
                // Remove defineSynchedData (both plain override and @Inject)
                cn.methods.removeIf(m -> m.name.equals("defineSynchedData"));
                for (MethodNode m : cn.methods) {
                    if (m.name.equals(getterName) && m.desc.equals("()Z")) {
                        rewriteBoolGetter(m, cn.name, newField);
                    } else if (m.name.equals(setterName) && m.desc.equals("(Z)V")) {
                        rewriteBoolSetter(m, cn.name, newField);
                    }
                }
            }
        } else if (hasField(cn, newField)) {
            already++;
        } else {
            throw new IllegalStateException("Neither " + oldField + " nor " + newField + " found in " + cn.name);
        }

        if (isEndermite) {
            MethodNode addSave = null;
            MethodNode readSave = null;
            for (MethodNode m : cn.methods) {
                if (m.name.equals("addAdditionalSaveData")) addSave = m;
                if (m.name.equals("readAdditionalSaveData")) readSave = m;
            }
            if (addSave == null || readSave == null) {
                throw new IllegalStateException("Missing save/load methods in EndermiteMixin");
            }
            if (!hasAnnotation(addSave.visibleAnnotations, INJECT)) {
                pending++;
                changed = true;
                if (!checkOnly) {
                    convertEndermiteSave(addSave, cn.name, true);
                    convertEndermiteSave(readSave, cn.name, false);
                }
            } else {
                already++;
            }
        }
        return changed;
    }

    static void convertEndermiteSave(MethodNode mn, String owner, boolean isAdd) {
        mn.access = Opcodes.ACC_PRIVATE;
        mn.desc = isAdd ? "(L" + VALUE_OUT + ";" + CALLBACK + ")V" : "(L" + VALUE_IN + ";" + CALLBACK + ")V";
        mn.visibleAnnotations = new ArrayList<>();
        AnnotationNode inj = new AnnotationNode(INJECT);
        inj.visit("method", List.of(isAdd ? "addAdditionalSaveData" : "readAdditionalSaveData"));
        AnnotationNode at = new AnnotationNode(AT);
        at.visit("value", "TAIL");
        inj.visit("at", List.of(at));
        mn.visibleAnnotations.add(inj);
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        if (isAdd) {
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mn.instructions.add(new LdcInsnNode("FromBottle"));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "fromBottle", "()Z", false));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VALUE_OUT, "putBoolean", "(Ljava/lang/String;Z)V", true));
        } else {
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mn.instructions.add(new LdcInsnNode("FromBottle"));
            mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VALUE_IN, "getBooleanOr", "(Ljava/lang/String;Z)Z", true));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "setFromBottle", "(Z)V", false));
        }
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
    }

    static boolean patchCommonsCompress(ClassNode cn, String oldOwner, String newOwner, String mName, String mDesc, boolean checkOnly) {
        int hits = 0;
        int fixed = 0;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC && mName.equals(mi.name) && mDesc.equals(mi.desc)) {
                    if (oldOwner.equals(mi.owner)) {
                        hits++;
                        if (!checkOnly) {
                            mi.owner = newOwner;
                        }
                    } else if (newOwner.equals(mi.owner)) {
                        fixed++;
                    }
                }
            }
        }
        if (hits > 0) {
            pending++;
            return true;
        } else if (fixed > 0) {
            already++;
            return false;
        }
        throw new IllegalStateException("No matching call found in " + cn.name + " for " + mName);
    }

    static boolean patchTetraBucketCache(ClassNode cn, boolean checkOnly) {
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("appendHoverText")) {
                mn = m;
                break;
            }
        }
        if (mn == null) throw new IllegalStateException("Missing TetraBucketItem.appendHoverText");

        FieldInsnNode getCache = null;
        MethodInsnNode compute = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && cn.name.equals(fi.owner) && "TYPE_CACHE".equals(fi.name)) {
                getCache = fi;
            } else if (n instanceof MethodInsnNode mi && "java/util/Map".equals(mi.owner) && "computeIfAbsent".equals(mi.name)) {
                compute = mi;
            }
        }
        if (getCache == null || compute == null) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC && cn.name.equals(mi.owner) && "lambda$appendHoverText$0".equals(mi.name)) {
                    already++;
                    return false;
                }
            }
            throw new IllegalStateException("Unexpected TetraBucketItem.appendHoverText bytecode");
        }
        pending++;
        if (checkOnly) return false;

        // Remove TYPE_CACHE field and <clinit>
        cn.fields.removeIf(f -> f.name.equals("TYPE_CACHE"));
        cn.methods.removeIf(m -> m.name.equals("<clinit>"));

        // Replace sequence from GETSTATIC TYPE_CACHE .. INVOKEINTERFACE computeIfAbsent
        // Stack expects Optional<Holder<TetraVariant>> stored into local 11.
        // Local 8 = Optional<String> variantName, local 10 = RegistryLookup<TetraVariant>.
        AbstractInsnNode cur = getCache.getNext();
        while (cur != null && cur != compute) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            cur = next;
        }
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        ins.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                cn.name,
                "lambda$appendHoverText$0",
                "(Lnet/minecraft/core/HolderLookup$RegistryLookup;Ljava/lang/String;)Ljava/util/Optional;",
                false
        ));
        mn.instructions.insertBefore(getCache, ins);
        mn.instructions.remove(getCache);
        mn.instructions.remove(compute);
        return true;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path work = Path.of(args[1]);

        // 0: BeeMixin
        ClassNode c0 = new ClassNode();
        new ClassReader(read(work, 0)).accept(c0, ClassReader.EXPAND_FRAMES);
        boolean ch0 = patchForeignSyncedData(c0, "FROM_BOTTLE", "oalgo$fromBottle", "fromBottle", "setFromBottle", false, checkOnly);
        ch0 |= patchLazyOrElseSafe(c0, checkOnly);
        if (!checkOnly && ch0) verifyAndWrite(work, 0, c0);

        // 1: EndermiteMixin
        ClassNode c1 = new ClassNode();
        new ClassReader(read(work, 1)).accept(c1, ClassReader.EXPAND_FRAMES);
        boolean ch1 = patchForeignSyncedData(c1, "FROM_BOTTLE", "oalgo$fromBottle", "fromBottle", "setFromBottle", true, checkOnly);
        ch1 |= patchLazyOrElseSafe(c1, checkOnly);
        if (!checkOnly && ch1) verifyAndWrite(work, 1, c1);

        // 2: SilverfishMixin
        ClassNode c2 = new ClassNode();
        new ClassReader(read(work, 2)).accept(c2, ClassReader.EXPAND_FRAMES);
        boolean ch2 = patchForeignSyncedData(c2, "FROM_BOTTLE", "oalgo$fromBottle", "fromBottle", "setFromBottle", false, checkOnly);
        ch2 |= patchLazyOrElseSafe(c2, checkOnly);
        if (!checkOnly && ch2) verifyAndWrite(work, 2, c2);

        // 3: SquidMixin
        ClassNode c3 = new ClassNode();
        new ClassReader(read(work, 3)).accept(c3, ClassReader.EXPAND_FRAMES);
        boolean ch3 = patchForeignSyncedData(c3, "FROM_BUCKET", "oalgo$fromBucket", "fromBucket", "setFromBucket", false, checkOnly);
        ch3 |= patchLazyOrElseSafe(c3, checkOnly);
        if (!checkOnly && ch3) verifyAndWrite(work, 3, c3);

        // 4: BucketableWaterAnimal
        ClassNode c4 = new ClassNode();
        new ClassReader(read(work, 4)).accept(c4, ClassReader.EXPAND_FRAMES);
        boolean ch4 = patchLazyOrElseSafe(c4, checkOnly);
        if (!checkOnly && ch4) verifyAndWrite(work, 4, c4);

        // 5: Pike
        ClassNode c5 = new ClassNode();
        new ClassReader(read(work, 5)).accept(c5, ClassReader.EXPAND_FRAMES);
        boolean ch5 = patchLazyOrElseSafe(c5, checkOnly);
        if (!checkOnly && ch5) verifyAndWrite(work, 5, c5);

        // 6: AtmosphericTemplatePools
        ClassNode c6 = new ClassNode();
        new ClassReader(read(work, 6)).accept(c6, ClassReader.EXPAND_FRAMES);
        boolean ch6 = patchCommonsCompress(
                c6,
                "org/apache/commons/compress/utils/Lists",
                "com/google/common/collect/Lists",
                "newArrayList",
                "()Ljava/util/ArrayList;",
                checkOnly
        );
        if (!checkOnly && ch6) verifyAndWrite(work, 6, c6);

        // 7: ModdedBiomeSlice
        ClassNode c7 = new ClassNode();
        new ClassReader(read(work, 7)).accept(c7, ClassReader.EXPAND_FRAMES);
        boolean ch7 = patchCommonsCompress(
                c7,
                "org/apache/commons/compress/utils/Sets",
                "com/google/common/collect/Sets",
                "newHashSet",
                "([Ljava/lang/Object;)Ljava/util/HashSet;",
                checkOnly
        );
        if (!checkOnly && ch7) verifyAndWrite(work, 7, c7);

        // 8: TetraBucketItem
        ClassNode c8 = new ClassNode();
        new ClassReader(read(work, 8)).accept(c8, ClassReader.EXPAND_FRAMES);
        boolean ch8 = patchTetraBucketCache(c8, checkOnly);
        if (!checkOnly && ch8) verifyAndWrite(work, 8, c8);

        System.out.println("RESULT pending=" + pending + " already=" + already);
    }
}
"""


def run_asm(jar_path: Path, check_only: bool) -> tuple[int, int, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    asm_cp = ";".join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="s26_abnormals_") as td:
        work = Path(td)
        src = work / "PatchSlice26Abnormals.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        r = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(work), str(src)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for i, tc in enumerate(CLASS_TARGETS):
                if tc not in names:
                    raise RuntimeError(f"PRECONDITION_MISMATCH: missing {tc} in {jar_path}")
                (work / f"in_{i}.class").write_bytes(zf.read(tc))
        mode = "check" if check_only else "apply"
        r = subprocess.run([str(java), "-cp", f"{work};{asm_cp}", "PatchSlice26Abnormals", mode, str(work)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"PatchSlice26Abnormals failed:\n{r.stderr}\n{r.stdout}")
        line = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1]
        kv = dict(tok.split("=") for tok in line.split()[1:])
        pending, already = int(kv["pending"]), int(kv["already"])
        repl: dict[str, bytes] = {}
        if not check_only:
            for i, tc in enumerate(CLASS_TARGETS):
                outp = work / f"out_{i}.class"
                if outp.exists():
                    repl[tc] = outp.read_bytes()
        return pending, already, repl


def check_assets(jar_path: Path, check_only: bool) -> tuple[int, int, dict[str, bytes]]:
    pending = 0
    already = 0
    repl: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if ASSET_ADZUKI not in names or ASSET_SONAR not in names:
            raise RuntimeError(f"PRECONDITION_MISMATCH: missing asset target in {jar_path}")
        adzuki_cur = zf.read(ASSET_ADZUKI).decode("utf-8")
        if adzuki_cur == ADZUKI_FIXED:
            already += 1
        else:
            pending += 1
            if not check_only:
                repl[ASSET_ADZUKI] = ADZUKI_FIXED.encode("utf-8")
        sonar_cur = zf.read(ASSET_SONAR).decode("utf-8")
        if sonar_cur == SONAR_FIXED:
            already += 1
        else:
            pending += 1
            if not check_only:
                repl[ASSET_SONAR] = SONAR_FIXED.encode("utf-8")
    return pending, already, repl


def inspect_jar_ok(jar_path: Path) -> None:
    verify_zip_integrity(jar_path)
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        if len(names) != len(set(names)):
            raise RuntimeError(f"DUPLICATE_ENTRIES in {jar_path}")
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jars/") and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    raise RuntimeError(f"BAD_JIJ compression: {info.filename}")


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="s26_abn_st_") as td:
        t1 = Path(td) / "a.jar"
        t2 = Path(td) / "b.jar"
        neg = Path(td) / "neg.jar"
        shutil.copy2(jar_path, t1)
        shutil.copy2(jar_path, t2)
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

        p0a, a0a, _ = run_asm(t1, True)
        p0b, a0b, _ = check_assets(t1, True)
        r0 = p0a + p0b

        _, _, repl_a = run_asm(t1, False)
        _, _, repl_b = check_assets(t1, False)
        repl1 = {**repl_a, **repl_b}
        if repl1:
            rewrite_jar_atomic(t1, repl1)
        inspect_jar_ok(t1)
        sha1 = sha256_file(t1)

        p1a, _, _ = run_asm(t1, True)
        p1b, _, _ = check_assets(t1, True)
        chk = p1a + p1b

        _, _, repl_a2 = run_asm(t1, False)
        _, _, repl_b2 = check_assets(t1, False)
        r2 = len(repl_a2) + len(repl_b2)
        sha_idem = sha256_file(t1)

        _, _, repl_b_a = run_asm(t2, False)
        _, _, repl_b_b = check_assets(t2, False)
        repl2 = {**repl_b_a, **repl_b_b}
        if repl2:
            rewrite_jar_atomic(t2, repl2)
        sha2 = sha256_file(t2)

        neg_ok = False
        try:
            run_asm(neg, True)
        except Exception:
            neg_ok = True

        idem = (sha1 == sha_idem) and (r2 == 0)
        det = (sha1 == sha2)
        print(f"SELF_TEST r0={r0} r1={len(repl1)} chk={chk} r2={r2} IDEM={idem} DET={det} NEG={neg_ok} testzip=None dups=0 bad_jij=[] sha={sha1}")
        return 0 if (chk == 0 and idem and det and neg_ok) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    jar_path = Path(args.jar)

    if args.self_test:
        return self_test(jar_path)
    if args.check:
        pa, aa, _ = run_asm(jar_path, True)
        pb, ab, _ = check_assets(jar_path, True)
        print(f"CHECK pending={pa + pb} already={aa + ab}")
        return 0 if (pa + pb) == 0 else 1
    if args.apply:
        _, _, repl_a = run_asm(jar_path, False)
        _, _, repl_b = check_assets(jar_path, False)
        repl = {**repl_a, **repl_b}
        if repl:
            rewrite_jar_atomic(jar_path, repl)
        inspect_jar_ok(jar_path)
        print(f"APPLY updated={len(repl)} sha256={sha256_file(jar_path)} size={jar_path.stat().st_size}")
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
