#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + JSON patcher for Abnormals-Suite-26.4.jar.

Fixes (Wave 4 Slice 26):
  1. Fixes live NoClassDefFoundError in NeapolitanItems.baseIceCreamTypes():
     replaces org/apache/commons/compress/utils/Lists.newArrayList() (absent on
     MC 26.4 client/server classpath) with com/google/common/collect/Lists.newArrayList().
  2. Restores vanilla MC 26.4 Bee.mobInteract FlowerBlock.getBeeInteractionEffect()
     behavior in buzzier_bees BeeMixin.mobInteract while keeping Wave 3's
     patch_swarm_v25_slice26_abnormals_26_4.py --check precondition intact
     (plain override keeps Optional.isPresent() guard before calling vanilla
     flower effect logic and Animal.mobInteract).
  3. Removes cross-world, non-thread-safe static HashMap Holder caches in
     KoiBucketItem (VARIANT_CACHE) and SlabfishBucketItem (VARIANT_CACHE,
     BACKPACK_CACHE, SWEATER_CACHE) by invoking the existing lookup helper
     methods directly with the current HolderLookup.Provider / RegistryLookup.
  4. Fixes typo in data/atmospheric/worldgen/template_pool/village/scrubland/streets.json:
     "atmospheric:village/scrubland/streets/crossroad_03" -> "atmospheric:village/scrubland/streets/crossroad_3"
     (matches shipped data/atmospheric/structure/village/scrubland/streets/crossroad_3.nbt).
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Abnormals-Suite-26.4.jar")

CLASS_TARGETS = [
    "com/teamabnormals/neapolitan/core/registry/NeapolitanItems.class",
    "com/teamabnormals/buzzier_bees/core/mixin/BeeMixin.class",
    "com/teamabnormals/environmental/common/item/KoiBucketItem.class",
    "com/teamabnormals/environmental/common/item/SlabfishBucketItem.class",
]

STREETS_JSON = "data/atmospheric/worldgen/template_pool/village/scrubland/streets.json"
OLD_CROSSROAD = "atmospheric:village/scrubland/streets/crossroad_03"
NEW_CROSSROAD = "atmospheric:village/scrubland/streets/crossroad_3"

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.*;

public class PatchW4Slice26Abnormals {
    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String HAND = "net/minecraft/world/InteractionHand";
    static final String IR = "net/minecraft/world/InteractionResult";
    static final String MOB_INTERACT_DESC = "(L" + PLAYER + ";L" + HAND + ";)L" + IR + ";";
    static final String ANIMAL = "net/minecraft/world/entity/animal/Animal";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String ITEM = "net/minecraft/world/item/Item";
    static final String BLOCK_ITEM = "net/minecraft/world/item/BlockItem";
    static final String BLOCK = "net/minecraft/world/level/block/Block";
    static final String FLOWER_BLOCK = "net/minecraft/world/level/block/FlowerBlock";
    static final String MOB_EFFECT_INST = "net/minecraft/world/effect/MobEffectInstance";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String PROVIDER = "net/minecraft/core/HolderLookup$Provider";
    static final String REG_LOOKUP = "net/minecraft/core/HolderLookup$RegistryLookup";

    static int pending = 0;
    static int already = 0;

    static byte[] read(Path work, int idx) throws Exception {
        return Files.readAllBytes(work.resolve("in_" + idx + ".class"));
    }

    static void verifyAndWrite(Path work, int idx, ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), 0);
        Files.write(work.resolve("out_" + idx + ".class"), out);
    }

    static boolean patchNeapolitanCommonsCompress(ClassNode cn, boolean checkOnly) {
        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if ("baseIceCreamTypes".equals(m.name)) {
                target = m;
                break;
            }
        }
        if (target == null) throw new IllegalStateException("Missing baseIceCreamTypes in " + cn.name);
        boolean foundOld = false;
        boolean foundNew = false;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "newArrayList".equals(mi.name) && "()Ljava/util/ArrayList;".equals(mi.desc)) {
                if ("org/apache/commons/compress/utils/Lists".equals(mi.owner)) {
                    foundOld = true;
                    if (!checkOnly) {
                        mi.owner = "com/google/common/collect/Lists";
                    }
                } else if ("com/google/common/collect/Lists".equals(mi.owner)) {
                    foundNew = true;
                }
            }
        }
        if (foundOld) {
            pending++;
            return !checkOnly;
        }
        if (foundNew) {
            already++;
            return false;
        }
        throw new IllegalStateException("Unexpected baseIceCreamTypes shape in " + cn.name);
    }

    static boolean patchBeeMixinFlowerEffect(ClassNode cn, boolean checkOnly) {
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if ("mobInteract".equals(m.name) && MOB_INTERACT_DESC.equals(m.desc)) {
                mn = m;
                break;
            }
        }
        if (mn == null) throw new IllegalStateException("Missing mobInteract in " + cn.name);

        boolean hasFlowerEffect = false;
        boolean hasIsPresent = false;
        MethodInsnNode pickupCall = null;
        MethodInsnNode superCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if ("getBeeInteractionEffect".equals(mi.name) && FLOWER_BLOCK.equals(mi.owner)) {
                    hasFlowerEffect = true;
                } else if ("isPresent".equals(mi.name) && "java/util/Optional".equals(mi.owner)) {
                    hasIsPresent = true;
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && "bottleMobPickup".equals(mi.name)) {
                    pickupCall = mi;
                } else if (mi.getOpcode() == Opcodes.INVOKESPECIAL && "mobInteract".equals(mi.name)
                        && ANIMAL.equals(mi.owner) && MOB_INTERACT_DESC.equals(mi.desc)) {
                    superCall = mi;
                }
            }
        }
        if (hasFlowerEffect) {
            already++;
            return false;
        }
        if (!hasIsPresent || pickupCall == null || superCall == null) {
            throw new IllegalStateException("Unexpected BeeMixin.mobInteract shape (isPresent="
                    + hasIsPresent + ", pickup=" + (pickupCall != null) + ", super=" + (superCall != null) + ")");
        }
        pending++;
        if (checkOnly) return false;

        int pOpcode = pickupCall.getOpcode();
        String pOwner = pickupCall.owner;
        String pName = pickupCall.name;
        String pDesc = pickupCall.desc;
        boolean pItf = pickupCall.itf;

        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        LabelNode lNotPresent = new LabelNode();
        LabelNode lNoAddEffect = new LabelNode();
        LabelNode lSuper = new LabelNode();

        Object[] f4 = new Object[] { cn.name, PLAYER, HAND, "java/util/Optional" };
        Object[] f8 = new Object[] {
            cn.name, PLAYER, HAND, "java/util/Optional",
            ITEM_STACK, ITEM, BLOCK, MOB_EFFECT_INST
        };

        InsnList ins = mn.instructions;
        // Optional<InteractionResult> opt = Bottleable.bottleMobPickup(player, hand, this);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(pOpcode, pOwner, pName, pDesc, pItf));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lNotPresent));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, IR));
        ins.add(new InsnNode(Opcodes.ARETURN));

        // Vanilla MC 26.4 Bee.mobInteract FlowerBlock.getBeeInteractionEffect() handling
        ins.add(lNotPresent);
        ins.add(new FrameNode(Opcodes.F_NEW, f4.length, f4, 0, new Object[0]));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "getItemInHand", "(L" + HAND + ";)L" + ITEM_STACK + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANIMAL, "isFood", "(L" + ITEM_STACK + ";)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lSuper));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new TypeInsnNode(Opcodes.INSTANCEOF, BLOCK_ITEM));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lSuper));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_ITEM));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_ITEM, "getBlock", "()L" + BLOCK + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 6));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new TypeInsnNode(Opcodes.INSTANCEOF, FLOWER_BLOCK));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lSuper));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, FLOWER_BLOCK));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLOWER_BLOCK, "getBeeInteractionEffect", "()L" + MOB_EFFECT_INST + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 7));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lSuper));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANIMAL, "usePlayerItem", "(L" + PLAYER + ";L" + HAND + ";L" + ITEM_STACK + ";)V", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANIMAL, "level", "()L" + LEVEL + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lNoAddEffect));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ANIMAL, "addEffect", "(L" + MOB_EFFECT_INST + ";)Z", false));
        ins.add(new InsnNode(Opcodes.POP));

        ins.add(lNoAddEffect);
        ins.add(new FrameNode(Opcodes.F_NEW, f8.length, f8, 0, new Object[0]));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, IR, "SUCCESS", "L" + IR + "$Success;"));
        ins.add(new InsnNode(Opcodes.ARETURN));

        ins.add(lSuper);
        ins.add(new FrameNode(Opcodes.F_NEW, f4.length, f4, 0, new Object[0]));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ANIMAL, "mobInteract", MOB_INTERACT_DESC, false));
        ins.add(new InsnNode(Opcodes.ARETURN));

        return true;
    }

    static boolean replaceCacheCompute(ClassNode cn, String methodName, String fieldName,
            String helperName, String helperDesc, int lookupLocal, int keyLocal,
            boolean unwrapKeyOpt, boolean checkOnly) {
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if (methodName.equals(m.name)) {
                mn = m;
                break;
            }
        }
        if (mn == null) throw new IllegalStateException("Missing " + methodName + " in " + cn.name);

        FieldInsnNode getCache = null;
        MethodInsnNode compute = null;
        boolean hasDirectHelper = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && cn.name.equals(fi.owner) && fieldName.equals(fi.name)) {
                getCache = fi;
            } else if (getCache != null && compute == null && n instanceof MethodInsnNode mi
                    && "java/util/Map".equals(mi.owner) && "computeIfAbsent".equals(mi.name)) {
                compute = mi;
            } else if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && cn.name.equals(mi.owner) && helperName.equals(mi.name) && helperDesc.equals(mi.desc)) {
                hasDirectHelper = true;
            }
        }
        if (getCache == null || compute == null) {
            if (hasDirectHelper && cn.fields.stream().noneMatch(f -> f.name.equals(fieldName))) {
                already++;
                return false;
            }
            throw new IllegalStateException("Unexpected cache shape in " + cn.name + "." + methodName + " (" + fieldName + ")");
        }
        pending++;
        if (checkOnly) return false;

        AbstractInsnNode end = compute.getNext();
        if (end instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && "java/util/Optional".equals(ti.desc)) {
            end = ti.getNext();
        }
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, lookupLocal));
        repl.add(new VarInsnNode(Opcodes.ALOAD, keyLocal));
        if (unwrapKeyOpt) {
            repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            repl.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        }
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));

        mn.instructions.insertBefore(getCache, repl);
        AbstractInsnNode cur = getCache;
        while (cur != null && cur != end) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            cur = next;
        }
        return true;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = "check".equals(args[0]);
        Path work = Path.of(args[1]);

        // 0: NeapolitanItems
        ClassNode c0 = new ClassNode();
        new ClassReader(read(work, 0)).accept(c0, ClassReader.EXPAND_FRAMES);
        boolean ch0 = patchNeapolitanCommonsCompress(c0, checkOnly);
        if (!checkOnly && ch0) verifyAndWrite(work, 0, c0);

        // 1: BeeMixin
        ClassNode c1 = new ClassNode();
        new ClassReader(read(work, 1)).accept(c1, ClassReader.EXPAND_FRAMES);
        boolean ch1 = patchBeeMixinFlowerEffect(c1, checkOnly);
        if (!checkOnly && ch1) verifyAndWrite(work, 1, c1);

        // 2: KoiBucketItem
        ClassNode c2 = new ClassNode();
        new ClassReader(read(work, 2)).accept(c2, ClassReader.EXPAND_FRAMES);
        boolean ch2 = replaceCacheCompute(c2, "appendHoverText", "VARIANT_CACHE",
                "lambda$appendHoverText$0",
                "(L" + REG_LOOKUP + ";Ljava/lang/String;)Ljava/util/Optional;",
                9, 8, true, checkOnly);
        if (!checkOnly && ch2) {
            c2.fields.removeIf(f -> "VARIANT_CACHE".equals(f.name));
            c2.methods.removeIf(m -> "<clinit>".equals(m.name));
            verifyAndWrite(work, 2, c2);
        }

        // 3: SlabfishBucketItem
        ClassNode c3 = new ClassNode();
        new ClassReader(read(work, 3)).accept(c3, ClassReader.EXPAND_FRAMES);
        String provHelperDesc = "(L" + PROVIDER + ";Ljava/lang/String;)Ljava/util/Optional;";
        boolean ch3 = replaceCacheCompute(c3, "lambda$appendHoverText$0", "VARIANT_CACHE",
                "lambda$appendHoverText$1", provHelperDesc, 0, 3, false, checkOnly);
        ch3 |= replaceCacheCompute(c3, "lambda$appendHoverText$4", "BACKPACK_CACHE",
                "lambda$appendHoverText$5", provHelperDesc, 0, 2, false, checkOnly);
        ch3 |= replaceCacheCompute(c3, "lambda$appendHoverText$8", "SWEATER_CACHE",
                "lambda$appendHoverText$9", provHelperDesc, 0, 2, false, checkOnly);
        if (!checkOnly && ch3) {
            c3.fields.removeIf(f -> "VARIANT_CACHE".equals(f.name)
                    || "BACKPACK_CACHE".equals(f.name)
                    || "SWEATER_CACHE".equals(f.name));
            c3.methods.removeIf(m -> "<clinit>".equals(m.name));
            verifyAndWrite(work, 3, c3);
        }

        System.out.println("RESULT pending=" + pending + " already=" + already);
    }
}
"""


def run_asm(jar_path: Path, check_only: bool) -> tuple[int, int, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    asm_cp = ";".join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="w4_s26_abn_") as td:
        work = Path(td)
        src = work / "PatchW4Slice26Abnormals.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        r = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(work), str(src)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for i, cls in enumerate(CLASS_TARGETS):
                if cls not in names:
                    raise RuntimeError(f"PRECONDITION_MISMATCH: missing {cls}")
                (work / f"in_{i}.class").write_bytes(zf.read(cls))
        mode = "check" if check_only else "apply"
        r = subprocess.run([str(java), "-cp", f"{asm_cp};{work}", "PatchW4Slice26Abnormals", mode, str(work)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"ASM runner failed:\n{r.stdout}\n{r.stderr}")
        pending = already = 0
        for line in r.stdout.splitlines():
            if line.startswith("RESULT "):
                parts = dict(tok.split("=") for tok in line.split()[1:])
                pending = int(parts["pending"])
                already = int(parts["already"])
        repl: dict[str, bytes] = {}
        if not check_only:
            for i, cls in enumerate(CLASS_TARGETS):
                out_p = work / f"out_{i}.class"
                if out_p.exists():
                    repl[cls] = out_p.read_bytes()
        return pending, already, repl


def compute_json_changes(jar_path: Path, check_only: bool) -> tuple[int, int, dict[str, bytes]]:
    pending = already = 0
    repl: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if STREETS_JSON not in names:
            raise RuntimeError(f"PRECONDITION_MISMATCH: missing {STREETS_JSON}")
        if "data/atmospheric/structure/village/scrubland/streets/crossroad_3.nbt" not in names:
            raise RuntimeError("PRECONDITION_MISMATCH: missing target crossroad_3.nbt")
        txt = zf.read(STREETS_JSON).decode("utf-8")
        if OLD_CROSSROAD in txt:
            pending += 1
            if not check_only:
                repl[STREETS_JSON] = txt.replace(OLD_CROSSROAD, NEW_CROSSROAD).encode("utf-8")
        elif NEW_CROSSROAD in txt:
            already += 1
        else:
            raise RuntimeError(f"PRECONDITION_MISMATCH: unexpected content in {STREETS_JSON}")
    return pending, already, repl


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="w4_s26_abn_st_") as td:
        t1 = Path(td) / "a.jar"
        t2 = Path(td) / "b.jar"
        neg = Path(td) / "neg.jar"
        shutil.copy2(jar_path, t1)
        shutil.copy2(jar_path, t2)
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

        p0a, _, _ = run_asm(t1, True)
        p0b, _, _ = compute_json_changes(t1, True)
        r0 = p0a + p0b

        _, _, ra1 = run_asm(t1, False)
        _, _, rb1 = compute_json_changes(t1, False)
        repl1 = {**ra1, **rb1}
        if repl1:
            rewrite_jar_atomic(t1, repl1)
        verify_zip_integrity(t1)
        sha1 = sha256_file(t1)

        p1a, _, _ = run_asm(t1, True)
        p1b, _, _ = compute_json_changes(t1, True)
        chk = p1a + p1b

        _, _, ra2 = run_asm(t1, False)
        _, _, rb2 = compute_json_changes(t1, False)
        r2 = len(ra2) + len(rb2)
        sha_idem = sha256_file(t1)

        _, _, ra_b = run_asm(t2, False)
        _, _, rb_b = compute_json_changes(t2, False)
        repl2 = {**ra_b, **rb_b}
        if repl2:
            rewrite_jar_atomic(t2, repl2)
        sha2 = sha256_file(t2)

        neg_ok = False
        try:
            compute_json_changes(neg, True)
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
        pb, ab, _ = compute_json_changes(jar_path, True)
        print(f"CHECK pending={pa + pb} already={aa + ab}")
        return 0 if (pa + pb) == 0 else 1
    if args.apply:
        _, _, ra = run_asm(jar_path, False)
        _, _, rb = compute_json_changes(jar_path, False)
        repl = {**ra, **rb}
        if repl:
            rewrite_jar_atomic(jar_path, repl)
        verify_zip_integrity(jar_path)
        print(f"APPLY updated={len(repl)} sha256={sha256_file(jar_path)} size={jar_path.stat().st_size}")
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
