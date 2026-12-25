#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for AlexsCaves-Suite-26.4.jar (Wave 4 Slice 13).

Fixes proven runtime bugs missed in Wave 3:
  1. JAAD AAC runtime link/ICCE errors (reachable from Citadel Video -> jcodec AACDecoder):
     - `net/sourceforge/jaad/aac/AACException`: adds `public static AACException endOfStream()`
       (called by `NIOBitStream.readBit()` and `NIOBitStream.readBits(int)`).
     - `net/sourceforge/jaad/aac/syntax/BitStream`: implements `IBitStream` and adds
       `public static BitStream createBitStream(byte[])` (called by `AACDecoderConfig`).
     - `net/sourceforge/jaad/aac/AACDecoderConfig.parseMP4DecoderSpecificInfo([B)`:
       rewrites `PCE.decode(IBitStream)` -> `PCE.decode(BitStream)` to match declared method.
  2. `com/github/alexmodguy/alexscaves/server/item/BiomeTreatItem.finishUsingItem(...)`:
     replaces unchecked `Holder.unwrapKey().get()` with `orElse(null)` + null check falling
     through to `super.finishUsingItem(...)` (avoids `NoSuchElementException` on direct biomes).
  3. `com/github/alexmodguy/alexscaves/server/block/blockentity/ConversionCrucibleBlockEntity`:
     - `<clinit>`: switches `BIOME_COLORS` from `java.util.HashMap` to
       `java.util.concurrent.ConcurrentHashMap` (shared across client & integrated server).
     - `calculateBiomeColor(Optional)`: guards `opt == null || opt.isEmpty()` returning default
       sky-fog color `12638463` instead of throwing `NoSuchElementException` / NPE.
  4. `com/github/alexmodguy/alexscaves/server/message/UpdateCaveBiomeMapTagMessage.handle(...)`:
     null-checks `this.tag` before calling `CustomData.of(this.tag)` (`PacketBufferUtils.readTag`
     can return null on empty/malformed NBT).

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` + explicit `F_NEW`
frames; zero `COMPUTE_FRAMES`).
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

from jar_tools import find_asm_jars, find_java_tool, is_signature_entry, sha256_file

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\AlexsCaves-Suite-26.4.jar")
FIXED_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES: tuple[str, ...] = (
    "net/sourceforge/jaad/aac/AACException.class",
    "net/sourceforge/jaad/aac/syntax/BitStream.class",
    "net/sourceforge/jaad/aac/AACDecoderConfig.class",
    "com/github/alexmodguy/alexscaves/server/item/BiomeTreatItem.class",
    "com/github/alexmodguy/alexscaves/server/block/blockentity/ConversionCrucibleBlockEntity.class",
    "com/github/alexmodguy/alexscaves/server/message/UpdateCaveBiomeMapTagMessage.class",
)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchW4Mod13AC {
    static final String AAC_EXC = "net/sourceforge/jaad/aac/AACException";
    static final String BIT_STREAM = "net/sourceforge/jaad/aac/syntax/BitStream";
    static final String I_BIT_STREAM = "net/sourceforge/jaad/aac/syntax/IBitStream";
    static final String AAC_CFG = "net/sourceforge/jaad/aac/AACDecoderConfig";
    static final String PCE = "net/sourceforge/jaad/aac/syntax/PCE";
    static final String BIOME_TREAT = "com/github/alexmodguy/alexscaves/server/item/BiomeTreatItem";
    static final String CRUCIBLE = "com/github/alexmodguy/alexscaves/server/block/blockentity/ConversionCrucibleBlockEntity";
    static final String MAP_TAG_MSG = "com/github/alexmodguy/alexscaves/server/message/UpdateCaveBiomeMapTagMessage";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static void patchAACException(ClassNode cn, boolean[] changed) {
        if (findMethod(cn, "endOfStream", "()L" + AAC_EXC + ";") != null) return;
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "endOfStream", "()L" + AAC_EXC + ";", null, null);
        m.instructions.add(new TypeInsnNode(Opcodes.NEW, AAC_EXC));
        m.instructions.add(new InsnNode(Opcodes.DUP));
        m.instructions.add(new LdcInsnNode("end of stream"));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, AAC_EXC, "<init>", "(Ljava/lang/String;Z)V", false));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(m);
        changed[0] = true;
    }

    static void patchBitStream(ClassNode cn, boolean[] changed) {
        if (cn.interfaces == null) cn.interfaces = new ArrayList<>();
        if (!cn.interfaces.contains(I_BIT_STREAM)) {
            cn.interfaces.add(I_BIT_STREAM);
            changed[0] = true;
        }
        if (findMethod(cn, "createBitStream", "([B)L" + BIT_STREAM + ";") == null) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "createBitStream", "([B)L" + BIT_STREAM + ";", null, null);
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, BIT_STREAM));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BIT_STREAM, "<init>", "([B)V", false));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
            changed[0] = true;
        }
    }

    static void patchAACDecoderConfig(ClassNode cn, boolean[] changed) {
        MethodNode m = findMethod(cn, "parseMP4DecoderSpecificInfo", "([B)L" + AAC_CFG + ";");
        if (m == null) throw new IllegalStateException("Missing AACDecoderConfig.parseMP4DecoderSpecificInfo");
        boolean foundTarget = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(PCE) && mi.name.equals("decode")) {
                foundTarget = true;
                if (mi.desc.equals("(L" + I_BIT_STREAM + ";)V")) {
                    mi.desc = "(L" + BIT_STREAM + ";)V";
                    mi.itf = false;
                    changed[0] = true;
                }
            }
        }
        if (!foundTarget) throw new IllegalStateException("Missing PCE.decode call in AACDecoderConfig");
    }

    static void patchBiomeTreatItem(ClassNode cn, boolean[] changed) {
        String desc = "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/LivingEntity;)Lnet/minecraft/world/item/ItemStack;";
        MethodNode m = findMethod(cn, "finishUsingItem", desc);
        if (m == null) throw new IllegalStateException("Missing BiomeTreatItem.finishUsingItem");
        // Idempotency: check if unwrapKey is already followed by aconst_null + orElse
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/core/Holder") && mi.name.equals("unwrapKey")) {
                AbstractInsnNode nx = n.getNext();
                if (nx != null && nx.getOpcode() == Opcodes.ACONST_NULL) {
                    return;
                }
                if (!(nx instanceof MethodInsnNode gm) || !gm.owner.equals("java/util/Optional") || !gm.name.equals("get")) {
                    throw new IllegalStateException("Unexpected instruction after unwrapKey in BiomeTreatItem");
                }
                AbstractInsnNode castNode = gm.getNext();
                if (!(castNode instanceof TypeInsnNode ti) || ti.getOpcode() != Opcodes.CHECKCAST
                    || !ti.desc.equals("net/minecraft/resources/ResourceKey")) {
                    throw new IllegalStateException("Missing CHECKCAST ResourceKey in BiomeTreatItem");
                }
                // Find the target label for super.finishUsingItem (invokespecial CaveInfoItem.finishUsingItem)
                LabelNode superLbl = null;
                for (AbstractInsnNode k = castNode.getNext(); k != null; k = k.getNext()) {
                    if (k instanceof MethodInsnNode sm && sm.getOpcode() == Opcodes.INVOKESPECIAL && sm.name.equals("finishUsingItem")) {
                        // walk back to preceding LabelNode
                        for (AbstractInsnNode b = k; b != null; b = b.getPrevious()) {
                            if (b instanceof LabelNode ln) { superLbl = ln; break; }
                        }
                        break;
                    }
                }
                if (superLbl == null) throw new IllegalStateException("Cannot locate super.finishUsingItem label");
                LabelNode hasKey = new LabelNode();
                InsnList rep = new InsnList();
                rep.add(new InsnNode(Opcodes.ACONST_NULL));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                rep.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/ResourceKey"));
                rep.add(new InsnNode(Opcodes.DUP));
                rep.add(new JumpInsnNode(Opcodes.IFNONNULL, hasKey));
                rep.add(new InsnNode(Opcodes.POP));
                rep.add(new InsnNode(Opcodes.POP));
                rep.add(new JumpInsnNode(Opcodes.GOTO, superLbl));
                rep.add(hasKey);
                rep.add(new FrameNode(
                    Opcodes.F_NEW,
                    5,
                    new Object[]{
                        BIOME_TREAT,
                        "net/minecraft/world/item/ItemStack",
                        "net/minecraft/world/level/Level",
                        "net/minecraft/world/entity/LivingEntity",
                        "net/minecraft/world/entity/player/Player"
                    },
                    2,
                    new Object[]{BIOME_TREAT, "net/minecraft/resources/ResourceKey"}
                ));
                m.instructions.insert(castNode, rep);
                m.instructions.remove(gm);
                m.instructions.remove(castNode);
                changed[0] = true;
                return;
            }
        }
        throw new IllegalStateException("Missing Holder.unwrapKey in BiomeTreatItem.finishUsingItem");
    }

    static void patchConversionCrucible(ClassNode cn, boolean[] changed) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) throw new IllegalStateException("Missing ConversionCrucibleBlockEntity.<clinit>");
        boolean sawMap = false;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW) {
                if (ti.desc.equals("java/util/HashMap")) {
                    ti.desc = "java/util/concurrent/ConcurrentHashMap";
                    changed[0] = true;
                    sawMap = true;
                } else if (ti.desc.equals("java/util/concurrent/ConcurrentHashMap")) {
                    sawMap = true;
                }
            }
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                && mi.owner.equals("java/util/HashMap") && mi.name.equals("<init>")) {
                mi.owner = "java/util/concurrent/ConcurrentHashMap";
                mi.itf = false;
                changed[0] = true;
            }
        }
        if (!sawMap) throw new IllegalStateException("Missing BIOME_COLORS map init in ConversionCrucibleBlockEntity");

        MethodNode calc = findMethod(cn, "calculateBiomeColor", "(Ljava/util/Optional;)I");
        if (calc == null) throw new IllegalStateException("Missing ConversionCrucibleBlockEntity.calculateBiomeColor");
        AbstractInsnNode first = calc.instructions.getFirst();
        while (first instanceof LabelNode || first instanceof LineNumberNode) first = first.getNext();
        if (!(first instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0
            && first.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL)) {
            LabelNode lDefault = new LabelNode();
            LabelNode lCont = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new JumpInsnNode(Opcodes.IFNULL, lDefault));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
            guard.add(lDefault);
            guard.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/util/Optional"}, 0, new Object[0]));
            guard.add(new LdcInsnNode(12638463));
            guard.add(new InsnNode(Opcodes.IRETURN));
            guard.add(lCont);
            guard.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/util/Optional"}, 0, new Object[0]));
            calc.instructions.insertBefore(first, guard);
            changed[0] = true;
        }
    }

    static void patchUpdateCaveBiomeMapTagMessage(ClassNode cn, boolean[] changed) {
        String desc = "(L" + MAP_TAG_MSG + ";Lnet/neoforged/neoforge/network/handling/IPayloadContext;)V";
        MethodNode m = findMethod(cn, "handle", desc);
        if (m == null) throw new IllegalStateException("Missing UpdateCaveBiomeMapTagMessage.handle");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/item/component/CustomData") && mi.name.equals("of")) {
                // Verify tag field getfield exists right before CustomData.of
                AbstractInsnNode tagLoad = n.getPrevious();
                if (!(tagLoad instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.owner.equals(MAP_TAG_MSG) && fi.name.equals("tag"))) {
                    throw new IllegalStateException("Unexpected tag load before CustomData.of");
                }
                // Idempotency: if method already checks `this.tag == null` before `CustomData.of`, done
                for (AbstractInsnNode k = m.instructions.getFirst(); k != null && k != n; k = k.getNext()) {
                    if (k instanceof FieldInsnNode fk && fk.getOpcode() == Opcodes.GETFIELD
                        && fk.owner.equals(MAP_TAG_MSG) && fk.name.equals("tag")) {
                        AbstractInsnNode nx = fk.getNext();
                        while (nx instanceof LineNumberNode || nx instanceof LabelNode || nx instanceof FrameNode) {
                            nx = nx.getNext();
                        }
                        if (nx instanceof JumpInsnNode jk && jk.getOpcode() == Opcodes.IFNULL) {
                            return;
                        }
                    }
                }
                // Walk back to the `ifnull` checking found ItemStack (aload 4; ifnull L_ret)
                JumpInsnNode foundNullJump = null;
                for (AbstractInsnNode b = tagLoad; b != null; b = b.getPrevious()) {
                    if (b instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) {
                        foundNullJump = ji;
                        break;
                    }
                }
                if (foundNullJump == null) throw new IllegalStateException("Missing found-stack IFNULL in UpdateCaveBiomeMapTagMessage");
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new FieldInsnNode(Opcodes.GETFIELD, MAP_TAG_MSG, "tag", "Lnet/minecraft/nbt/CompoundTag;"));
                guard.add(new JumpInsnNode(Opcodes.IFNULL, foundNullJump.label));
                m.instructions.insert(foundNullJump, guard);
                changed[0] = true;
                return;
            }
        }
        throw new IllegalStateException("Missing CustomData.of in UpdateCaveBiomeMapTagMessage.handle");
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);
        String[] targets = {
            AAC_EXC + ".class",
            BIT_STREAM + ".class",
            AAC_CFG + ".class",
            BIOME_TREAT + ".class",
            CRUCIBLE + ".class",
            MAP_TAG_MSG + ".class"
        };
        int pending = 0;
        int patched = 0;
        for (String rel : targets) {
            byte[] raw = Files.readAllBytes(inDir.resolve(rel));
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
            boolean[] changed = {false};
            switch (cn.name) {
                case AAC_EXC -> patchAACException(cn, changed);
                case BIT_STREAM -> patchBitStream(cn, changed);
                case AAC_CFG -> patchAACDecoderConfig(cn, changed);
                case BIOME_TREAT -> patchBiomeTreatItem(cn, changed);
                case CRUCIBLE -> patchConversionCrucible(cn, changed);
                case MAP_TAG_MSG -> patchUpdateCaveBiomeMapTagMessage(cn, changed);
                default -> throw new IllegalStateException("Unexpected class " + cn.name);
            }
            if (changed[0]) {
                pending++;
                if (mode.equals("apply")) {
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] outBytes = cw.toByteArray();
                    Path dst = outDir.resolve(rel);
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, outBytes);
                    patched++;
                }
            }
            System.out.println((changed[0] ? "PENDING " : "PATCHED ") + rel);
        }
        System.out.println("SUMMARY mode=" + mode + " total=" + targets.length + " pending=" + pending + " patched=" + patched);
        if (mode.equals("check") && pending > 0) System.exit(2);
    }
}
"""


def run_helper(mode: str, jar_path: Path, out_jar: Path | None = None) -> tuple[int, str, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    with tempfile.TemporaryDirectory(prefix="w4m13_ac_") as td:
        tdir = Path(td)
        in_dir = tdir / "in"
        out_dir = tdir / "out"
        src = tdir / "PatchW4Mod13AC.java"
        src.write_text(JAVA_HELPER, encoding="utf-8")
        subprocess.run([javac, "-cp", cp, str(src)], check=True)
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    raise SystemExit(f"Missing target class in {jar_path}: {rel}")
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))
        proc = subprocess.run(
            [java, "-cp", f"{tdir}{os.pathsep}{cp}", "PatchW4Mod13AC", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        stdout = (proc.stdout or "") + (proc.stderr or "")
        repl: dict[str, bytes] = {}
        if mode == "apply" and proc.returncode == 0:
            for rel in TARGET_CLASSES:
                p = out_dir / rel
                if p.exists():
                    repl[rel] = p.read_bytes()
        if out_jar is not None and proc.returncode == 0 and repl:
            rewrite_jar(jar_path, out_jar, repl)
        return proc.returncode, stdout.strip(), repl


def rewrite_jar(src_jar: Path, dst_jar: Path, repl: dict[str, bytes]) -> None:
    tmp_path = dst_jar.with_suffix(dst_jar.suffix + ".tmp")
    with zipfile.ZipFile(src_jar, "r") as zin, zipfile.ZipFile(
        tmp_path, "w", allowZip64=True
    ) as zout:
        seen: set[str] = set()
        for info in zin.infolist():
            if info.filename in seen or is_signature_entry(info.filename):
                continue
            seen.add(info.filename)
            zi = zipfile.ZipInfo(info.filename, date_time=FIXED_TIME)
            zi.compress_type = info.compress_type
            zi.external_attr = info.external_attr
            data = repl.get(info.filename, zin.read(info.filename))
            zout.writestr(zi, data)
    os.replace(tmp_path, dst_jar)


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="w4m13_ac_st_") as td:
        tdir = Path(td)
        a1 = tdir / "a1.jar"
        a2 = tdir / "a2.jar"
        b1 = tdir / "b1.jar"
        shutil.copy2(jar_path, a1)
        rc1, out1, repl1 = run_helper("apply", a1, a1)
        if rc1 != 0:
            print("FAIL apply1:", out1)
            return 1
        h1 = sha256_file(a1)
        rc_chk, out_chk, _ = run_helper("check", a1)
        if rc_chk != 0:
            print("FAIL post-check:", out_chk)
            return 1
        shutil.copy2(a1, a2)
        rc2, out2, repl2 = run_helper("apply", a2, a2)
        h2 = sha256_file(a2)
        idem = rc2 == 0 and len(repl2) == 0 and h1 == h2

        shutil.copy2(jar_path, b1)
        rc3, out3, _ = run_helper("apply", b1, b1)
        det = rc3 == 0 and sha256_file(b1) == h1

        neg_jar = tdir / "neg.jar"
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(neg_jar, "w") as zout:
            for info in zin.infolist():
                data = zin.read(info.filename)
                if info.filename == TARGET_CLASSES[2]:
                    data = data.replace(b"parseMP4DecoderSpecificInfo", b"parseMP4DecoderSpecificXofo")
                zi = zipfile.ZipInfo(info.filename, date_time=FIXED_TIME)
                zi.compress_type = info.compress_type
                zout.writestr(zi, data)
        rc_neg, _, _ = run_helper("check", neg_jar)
        neg = rc_neg != 0
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} sha={h1[:16]} changed_r1={len(repl1)}")
        return 0 if (idem and det and neg) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    jar_path: Path = args.jar.resolve()
    if not jar_path.is_file():
        print(f"Missing JAR: {jar_path}", file=sys.stderr)
        return 1
    if args.self_test:
        return self_test(jar_path)
    if args.check:
        rc, out, _ = run_helper("check", jar_path)
        print(out)
        return rc
    rc, out, repl = run_helper("apply", jar_path, jar_path)
    print(out)
    if rc == 0:
        print(f"APPLIED changed={len(repl)} sha256={sha256_file(jar_path)}")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
