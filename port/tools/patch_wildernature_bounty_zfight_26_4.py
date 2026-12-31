#!/usr/bin/env python3
"""Fix WilderNature Bounty Board Z-fighting (LetsDo-Suite-26.4.jar).

Root cause:
  - In net.satisfy.wildernature.client.model.block.BountyBoardModel.getTexturedModelData(),
    Box #2 (main 28x18 wood panel: texOffs(0, 0).addBox(-6, -28, 0, 28, 18, 0)) and
    Box #3 (lower 28x5 wood brackets: texOffs(0, 26).addBox(-6, -8, 0, 28, 5, 0)) have
    depth = 0.0f with CubeDeformation(0.0f), making their NORTH and SOUTH quads coplanar
    at Z = 0.0.
  - Both BountyBoardModel.<init> (LambdaMetafactory BSM) and BountyBoardRenderer.submit
    use RenderTypes.entityCutout(Identifier), which in MC 26.4 maps to
    EntityRenderPipelineVariant.CUTOUT (hasBackFaceCulling = false). Coplanar front/back
    faces therefore Z-fight violently, including in Iris shadow passes.

Fixes applied (zero UV shift, all inside the [-1, +1] frame):
  1. BountyBoardModel.getTexturedModelData():
     - Box #2: CubeDeformation(0.0f) -> CubeDeformation(0.0f, 0.0f, 0.25f)
       (0.5px thickness: Z in [-0.25, +0.25], separates opaque front & back panels even
       in unculled Iris shadow passes with zero UV shift).
     - Box #3: CubeDeformation(0.0f) -> CubeDeformation(0.0f, 0.0f, 0.05f)
       (0.1px thickness: Z in [-0.05, +0.05], zero UV shift; back UV region is fully
       transparent so entityCutoutCull hides back faces cleanly).
     - "contracts" PartPose.offset(6.4f, 5.45f, -0.15f) -> -0.45f
       (keeps contract papers cleanly 0.20px in front of the -0.25f wood panel).
  2. BountyBoardModel.<init> LambdaMetafactory BSM handle:
     RenderTypes.entityCutout(Identifier) -> RenderTypes.entityCutoutCull(Identifier).
  3. BountyBoardRenderer.submit:
     RenderTypes.entityCutout(Identifier) -> RenderTypes.entityCutoutCull(Identifier).

Modes:
  --check JAR      exit code 0 only if all patches are already applied; never writes
  --apply JAR      patch the jar in place atomically; idempotent on re-run
  --self-test JAR  verify apply, idempotency, determinism, entry preservation, and ASM verification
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
    find_asm_jars,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

MODEL_TARGET = "net/satisfy/wildernature/client/model/block/BountyBoardModel.class"
RENDERER_TARGET = "net/satisfy/wildernature/client/render/block/BountyBoardRenderer.class"
TARGETS = (MODEL_TARGET, RENDERER_TARGET)

JAVA_SOURCE = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Handle;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchWilderNatureBountyZFight {
    static final String CUBE_LIST_BUILDER = "net/minecraft/client/model/geom/builders/CubeListBuilder";
    static final String CUBE_DEFORMATION = "net/minecraft/client/model/geom/builders/CubeDeformation";
    static final String PART_POSE = "net/minecraft/client/model/geom/PartPose";
    static final String RENDER_TYPES = "net/minecraft/client/renderer/rendertype/RenderTypes";
    static final String RENDER_TYPE_DESC = "(Lnet/minecraft/resources/Identifier;)Lnet/minecraft/client/renderer/rendertype/RenderType;";
    static final String ADD_BOX_DESC = "(FFFFFFL" + CUBE_DEFORMATION + ";)L" + CUBE_LIST_BUILDER + ";";
    static final String OFFSET_DESC = "(FFF)L" + PART_POSE + ";";
    static final String TEX_OFFS_DESC = "(II)L" + CUBE_LIST_BUILDER + ";";
    static final String CREATE_BUILDER_DESC = "()L" + CUBE_LIST_BUILDER + ";";
    static final String LAYER_DEF_DESC = "()Lnet/minecraft/client/model/geom/builders/LayerDefinition;";
    static final String MODEL_INIT_DESC = "(Lnet/minecraft/client/model/geom/ModelPart;)V";
    static final String RENDERER_SUBMIT_DESC =
        "(Lnet/satisfy/wildernature/client/render/block/BountyBoardRenderer$RenderState;"
        + "Lcom/mojang/blaze3d/vertex/PoseStack;"
        + "Lnet/minecraft/client/renderer/SubmitNodeCollector;"
        + "Lnet/minecraft/client/renderer/state/level/CameraRenderState;)V";

    static final float PANEL_GROW_Z = 0.25f;
    static final float BRACKET_GROW_Z = 0.05f;
    static final float CONTRACTS_Z_OLD = -0.15f;
    static final float CONTRACTS_Z_NEW = -0.45f;

    static boolean isRealInsn(AbstractInsnNode n) {
        int type = n.getType();
        return type != AbstractInsnNode.LABEL
            && type != AbstractInsnNode.LINE
            && type != AbstractInsnNode.FRAME;
    }

    static List<AbstractInsnNode> realInsns(InsnList list) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (isRealInsn(n)) {
                out.add(n);
            }
        }
        return out;
    }

    static Integer intValue(AbstractInsnNode n) {
        int op = n.getOpcode();
        if (op >= Opcodes.ICONST_M1 && op <= Opcodes.ICONST_5) {
            return op - Opcodes.ICONST_0;
        }
        if (n instanceof IntInsnNode i && (op == Opcodes.BIPUSH || op == Opcodes.SIPUSH)) {
            return i.operand;
        }
        if (n instanceof LdcInsnNode l && l.cst instanceof Integer iv) {
            return iv;
        }
        return null;
    }

    static Float floatValue(AbstractInsnNode n) {
        int op = n.getOpcode();
        if (op == Opcodes.FCONST_0) return 0.0f;
        if (op == Opcodes.FCONST_1) return 1.0f;
        if (op == Opcodes.FCONST_2) return 2.0f;
        if (n instanceof LdcInsnNode l && l.cst instanceof Float fv) {
            return fv;
        }
        return null;
    }

    static boolean near(Float actual, float expected) {
        return actual != null && Math.abs(actual - expected) < 1e-6f;
    }

    static boolean isMethodCall(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == opcode
            && m.owner.equals(owner)
            && m.name.equals(name)
            && m.desc.equals(desc);
    }

    static boolean isNewCubeDef(AbstractInsnNode n) {
        return n instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW && t.desc.equals(CUBE_DEFORMATION);
    }

    static int[] parseAndCheckDeformation(List<AbstractInsnNode> seq, int addBoxIdx, float targetGrowZ, String label, InsnList insns) {
        // Returns {pendingDelta, patchedDelta}.
        // Expects either:
        //   NEW CubeDeformation, DUP, F(0), <init>(F)V
        // or:
        //   NEW CubeDeformation, DUP, F(0), F(0), F(targetGrowZ), <init>(FFF)V
        if (addBoxIdx >= 4
                && isMethodCall(seq.get(addBoxIdx - 1), Opcodes.INVOKESPECIAL, CUBE_DEFORMATION, "<init>", "(F)V")
                && near(floatValue(seq.get(addBoxIdx - 2)), 0.0f)
                && seq.get(addBoxIdx - 3).getOpcode() == Opcodes.DUP
                && isNewCubeDef(seq.get(addBoxIdx - 4))) {
            AbstractInsnNode arg0 = seq.get(addBoxIdx - 2);
            AbstractInsnNode initCall = seq.get(addBoxIdx - 1);
            insns.insert(arg0, new LdcInsnNode(Float.valueOf(targetGrowZ)));
            insns.insert(arg0, new InsnNode(Opcodes.FCONST_0));
            ((MethodInsnNode) initCall).desc = "(FFF)V";
            return new int[]{1, 0};
        }
        if (addBoxIdx >= 6
                && isMethodCall(seq.get(addBoxIdx - 1), Opcodes.INVOKESPECIAL, CUBE_DEFORMATION, "<init>", "(FFF)V")
                && near(floatValue(seq.get(addBoxIdx - 2)), targetGrowZ)
                && near(floatValue(seq.get(addBoxIdx - 3)), 0.0f)
                && near(floatValue(seq.get(addBoxIdx - 4)), 0.0f)
                && seq.get(addBoxIdx - 5).getOpcode() == Opcodes.DUP
                && isNewCubeDef(seq.get(addBoxIdx - 6))) {
            return new int[]{0, 1};
        }
        throw new IllegalStateException("Unexpected CubeDeformation sequence for " + label + " at real index " + addBoxIdx);
    }

    static boolean matchesTexOffsAddBox(List<AbstractInsnNode> seq, int addBoxIdx, int defStartOffset,
                                        int u, int v, float ox, float oy, float oz, float w, float h, float d) {
        int base = addBoxIdx - defStartOffset - 9;
        if (base < 0) return false;
        Integer tu = intValue(seq.get(base));
        Integer tv = intValue(seq.get(base + 1));
        if (tu == null || tv == null || tu != u || tv != v) return false;
        if (!isMethodCall(seq.get(base + 2), Opcodes.INVOKEVIRTUAL, CUBE_LIST_BUILDER, "texOffs", TEX_OFFS_DESC)) return false;
        return near(floatValue(seq.get(base + 3)), ox)
            && near(floatValue(seq.get(base + 4)), oy)
            && near(floatValue(seq.get(base + 5)), oz)
            && near(floatValue(seq.get(base + 6)), w)
            && near(floatValue(seq.get(base + 7)), h)
            && near(floatValue(seq.get(base + 8)), d);
    }

    static boolean isTargetBox(List<AbstractInsnNode> seq, int addBoxIdx,
                               int u, int v, float ox, float oy, float oz, float w, float h, float d) {
        return matchesTexOffsAddBox(seq, addBoxIdx, 4, u, v, ox, oy, oz, w, h, d)
            || matchesTexOffsAddBox(seq, addBoxIdx, 6, u, v, ox, oy, oz, w, h, d);
    }

    static byte[] verifyAndWrite(ClassReader cr, ClassNode cn, Path outPath) throws Exception {
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassNode checkNode = new ClassNode();
        ClassReader checkReader = new ClassReader(out);
        checkReader.accept(checkNode, 0);
        for (MethodNode m : checkNode.methods) {
            new Analyzer<>(new BasicVerifier()).analyze(checkNode.name, m);
        }
        ClassReader check2 = new ClassReader(out);
        check2.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);

        Files.write(outPath, out);
        return out;
    }

    static int patchModel(Path inPath, Path outPath) throws Exception {
        ClassReader cr = new ClassReader(Files.readAllBytes(inPath));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        int bsmPending = 0, bsmPatched = 0;
        int box2Pending = 0, box2Patched = 0;
        int box3Pending = 0, box3Patched = 0;
        int contractsPending = 0, contractsPatched = 0;
        boolean sawInit = false;
        boolean sawModelData = false;

        for (MethodNode m : cn.methods) {
            if (m.name.equals("<init>") && m.desc.equals(MODEL_INIT_DESC)) {
                sawInit = true;
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof InvokeDynamicInsnNode indy
                            && indy.bsm.getOwner().equals("java/lang/invoke/LambdaMetafactory")
                            && indy.bsmArgs != null && indy.bsmArgs.length >= 2
                            && indy.bsmArgs[1] instanceof Handle h
                            && h.getTag() == Opcodes.H_INVOKESTATIC
                            && h.getOwner().equals(RENDER_TYPES)
                            && h.getDesc().equals(RENDER_TYPE_DESC)) {
                        if (h.getName().equals("entityCutout")) {
                            indy.bsmArgs[1] = new Handle(
                                h.getTag(), h.getOwner(), "entityCutoutCull", h.getDesc(), h.isInterface());
                            bsmPending++;
                        } else if (h.getName().equals("entityCutoutCull")) {
                            bsmPatched++;
                        }
                    }
                }
            } else if (m.name.equals("getTexturedModelData") && m.desc.equals(LAYER_DEF_DESC)) {
                sawModelData = true;
                List<AbstractInsnNode> seq = realInsns(m.instructions);
                for (int i = 0; i < seq.size(); i++) {
                    AbstractInsnNode n = seq.get(i);
                    if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, CUBE_LIST_BUILDER, "addBox", ADD_BOX_DESC)) {
                        if (isTargetBox(seq, i, 0, 0, -6.0f, -28.0f, 0.0f, 28.0f, 18.0f, 0.0f)) {
                            int[] delta = parseAndCheckDeformation(seq, i, PANEL_GROW_Z, "Box #2 (main wood panel)", m.instructions);
                            box2Pending += delta[0];
                            box2Patched += delta[1];
                        } else if (isTargetBox(seq, i, 0, 26, -6.0f, -8.0f, 0.0f, 28.0f, 5.0f, 0.0f)) {
                            int[] delta = parseAndCheckDeformation(seq, i, BRACKET_GROW_Z, "Box #3 (lower brackets)", m.instructions);
                            box3Pending += delta[0];
                            box3Patched += delta[1];
                        }
                    } else if (isMethodCall(n, Opcodes.INVOKESTATIC, PART_POSE, "offset", OFFSET_DESC) && i >= 5) {
                        if (seq.get(i - 5) instanceof LdcInsnNode nameLdc
                                && "contracts".equals(nameLdc.cst)
                                && isMethodCall(seq.get(i - 4), Opcodes.INVOKESTATIC, CUBE_LIST_BUILDER, "create", CREATE_BUILDER_DESC)
                                && near(floatValue(seq.get(i - 3)), 6.4f)
                                && near(floatValue(seq.get(i - 2)), 5.45f)) {
                            Float z = floatValue(seq.get(i - 1));
                            if (near(z, CONTRACTS_Z_OLD)) {
                                if (seq.get(i - 1) instanceof LdcInsnNode zLdc) {
                                    zLdc.cst = Float.valueOf(CONTRACTS_Z_NEW);
                                } else {
                                    m.instructions.set(seq.get(i - 1), new LdcInsnNode(Float.valueOf(CONTRACTS_Z_NEW)));
                                }
                                contractsPending++;
                            } else if (near(z, CONTRACTS_Z_NEW)) {
                                contractsPatched++;
                            } else {
                                throw new IllegalStateException("Unexpected contracts Z offset: " + z);
                            }
                        }
                    }
                }
            }
        }

        if (!sawInit || !sawModelData) {
            throw new IllegalStateException("Missing expected methods in BountyBoardModel: init=" + sawInit + " modelData=" + sawModelData);
        }
        if (bsmPending + bsmPatched != 1) {
            throw new IllegalStateException("BountyBoardModel.<init> BSM count mismatch: pending=" + bsmPending + " patched=" + bsmPatched);
        }
        if (box2Pending + box2Patched != 1) {
            throw new IllegalStateException("BountyBoardModel Box #2 count mismatch: pending=" + box2Pending + " patched=" + box2Patched);
        }
        if (box3Pending + box3Patched != 1) {
            throw new IllegalStateException("BountyBoardModel Box #3 count mismatch: pending=" + box3Pending + " patched=" + box3Patched);
        }
        if (contractsPending + contractsPatched != 1) {
            throw new IllegalStateException("BountyBoardModel contracts offset count mismatch: pending=" + contractsPending + " patched=" + contractsPatched);
        }

        int pending = bsmPending + box2Pending + box3Pending + contractsPending;
        if (pending > 0) {
            verifyAndWrite(cr, cn, outPath);
        }
        System.out.println("MODEL_PENDING=" + pending
            + " bsm=" + bsmPending + "/" + bsmPatched
            + " box2=" + box2Pending + "/" + box2Patched
            + " box3=" + box3Pending + "/" + box3Patched
            + " contracts=" + contractsPending + "/" + contractsPatched);
        return pending;
    }

    static int patchRenderer(Path inPath, Path outPath) throws Exception {
        ClassReader cr = new ClassReader(Files.readAllBytes(inPath));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        int pending = 0, patched = 0;
        boolean sawSubmit = false;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("submit") || !m.desc.equals(RENDERER_SUBMIT_DESC)) {
                continue;
            }
            sawSubmit = true;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode call
                        && call.getOpcode() == Opcodes.INVOKESTATIC
                        && call.owner.equals(RENDER_TYPES)
                        && call.desc.equals(RENDER_TYPE_DESC)) {
                    if (call.name.equals("entityCutout")) {
                        call.name = "entityCutoutCull";
                        pending++;
                    } else if (call.name.equals("entityCutoutCull")) {
                        patched++;
                    }
                }
            }
        }
        if (!sawSubmit) {
            throw new IllegalStateException("Missing BountyBoardRenderer.submit method");
        }
        if (pending + patched != 1) {
            throw new IllegalStateException("BountyBoardRenderer.submit RenderTypes call count mismatch: pending=" + pending + " patched=" + patched);
        }
        if (pending > 0) {
            verifyAndWrite(cr, cn, outPath);
        }
        System.out.println("RENDERER_PENDING=" + pending + " call=" + pending + "/" + patched);
        return pending;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 4) {
            throw new IllegalArgumentException("Expected: modelIn modelOut rendererIn rendererOut");
        }
        int modelPending = patchModel(Path.of(args[0]), Path.of(args[1]));
        int rendererPending = patchRenderer(Path.of(args[2]), Path.of(args[3]));
        System.out.println("TOTAL_PENDING=" + (modelPending + rendererPending));
    }
}
"""


def rewrite_jar_safe(jar_path: Path, replacements: dict[str, bytes]) -> list[str]:
    """Atomically replace entries, force ZIP_STORED on META-INF/jarjar/*.jar, and strip signatures."""
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    stripped_sigs: list[str] = []
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    name = info.filename
                    if name in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {name}")
                    seen.add(name)
                    if is_signature_entry(name):
                        stripped_sigs.append(name)
                        continue
                    data = replacements.get(name)
                    if data is None:
                        data = zin.read(name)
                    out_info = zipfile.ZipInfo(name, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = b""
                    if (
                        info.is_dir()
                        or info.compress_type == zipfile.ZIP_STORED
                        or (name.startswith("META-INF/jarjar/") and name.endswith(".jar"))
                    ):
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    write_zip_entry(zout, out_info, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
            for info in zchk.infolist():
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                    if info.compress_type != zipfile.ZIP_STORED:
                        raise ValueError(f"Nested jar not ZIP_STORED: {info.filename}")
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
        return stripped_sigs
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def compute_replacements(jar: Path, asm_cp: str) -> tuple[dict[str, bytes], str]:
    """Return ({entry: new_bytes}, java_stdout) for pending patches; empty dict if already patched."""
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        model_in, model_out = tmp / "Model.in.class", tmp / "Model.out.class"
        ren_in, ren_out = tmp / "Renderer.in.class", tmp / "Renderer.out.class"
        with zipfile.ZipFile(jar, "r") as archive:
            names = set(archive.namelist())
            for target in TARGETS:
                if target not in names:
                    raise RuntimeError(f"Missing target class in {jar.name}: {target}")
            model_in.write_bytes(archive.read(MODEL_TARGET))
            ren_in.write_bytes(archive.read(RENDERER_TARGET))
        java_file = tmp / "PatchWilderNatureBountyZFight.java"
        java_file.write_text(JAVA_SOURCE, encoding="utf-8")
        res_c = subprocess.run(
            [javac, "-cp", asm_cp, "-d", str(tmp), str(java_file)],
            capture_output=True,
            text=True,
        )
        if res_c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{res_c.stdout}\n{res_c.stderr}")
        res_r = subprocess.run(
            [java, "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchWilderNatureBountyZFight",
             str(model_in), str(model_out), str(ren_in), str(ren_out)],
            capture_output=True,
            text=True,
        )
        if res_r.returncode != 0:
            raise RuntimeError(f"java patcher failed:\n{res_r.stdout}\n{res_r.stderr}")
        replacements: dict[str, bytes] = {}
        if model_out.is_file():
            replacements[MODEL_TARGET] = model_out.read_bytes()
        if ren_out.is_file():
            replacements[RENDERER_TARGET] = ren_out.read_bytes()
        return replacements, res_r.stdout.strip()


def apply(jar: Path, asm_cp: str) -> tuple[bool, str]:
    replacements, log = compute_replacements(jar, asm_cp)
    if replacements:
        stripped = rewrite_jar_safe(jar, replacements)
        if stripped:
            log += f" stripped_sigs={stripped}"
        return True, log
    return False, log


def self_test(jar: Path, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory() as folder:
        first, second = Path(folder) / "first.jar", Path(folder) / "second.jar"
        shutil.copy2(jar, first)
        shutil.copy2(jar, second)

        changed1, log1 = apply(first, asm_cp)
        digest1 = sha256_file(first)
        changed2, log2 = apply(first, asm_cp)
        idempotent = (not changed2) and (sha256_file(first) == digest1)

        pending_after, _ = compute_replacements(first, asm_cp)
        check_ok = not pending_after

        apply(second, asm_cp)
        deterministic = sha256_file(second) == digest1

        with zipfile.ZipFile(jar, "r") as old, zipfile.ZipFile(first, "r") as new:
            expected_names = [n for n in old.namelist() if not is_signature_entry(n)]
            same_names = expected_names == new.namelist()
            allowed = set(TARGETS)
            other = [
                n for n in expected_names
                if n not in allowed and old.read(n) != new.read(n)
            ]
            no_sigs = not any(is_signature_entry(n) for n in new.namelist())
            nested_stored = all(
                info.compress_type == zipfile.ZIP_STORED
                for info in new.infolist()
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
            )
            bad = new.testzip()

        print(log1.replace("\n", " | "))
        print(log2.replace("\n", " | "))
        print(
            f"SELF_TEST: changed={changed1} IDEM={idempotent} DET={deterministic} "
            f"CHECK_OK={check_ok} names={same_names} other={other} "
            f"no_sigs={no_sigs} nested_stored={nested_stored} testzip={bad}"
        )
        ok = (
            idempotent
            and deterministic
            and check_ok
            and same_names
            and not other
            and no_sigs
            and nested_stored
            and bad is None
        )
        return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    for name in ("--check", "--apply", "--self-test"):
        mode.add_argument(name, action="store_true")
    parser.add_argument("--asm-dir", default=None)
    parser.add_argument("jar", type=Path)
    args = parser.parse_args()
    if not args.jar.is_file():
        print(f"{args.jar}: no such jar", file=sys.stderr)
        return 2
    asm_cp = os.pathsep.join(str(path) for path in find_asm_jars(args.asm_dir))
    if args.self_test:
        return self_test(args.jar, asm_cp)
    if args.check:
        replacements, log = compute_replacements(args.jar, asm_cp)
        pending = bool(replacements)
        print(f"{'PENDING' if pending else 'OK'}: {args.jar.name} | {log.replace(chr(10), ' | ')}")
        return 1 if pending else 0
    changed, log = apply(args.jar, asm_cp)
    print(f"{'PATCHED' if changed else 'UNCHANGED'}: {args.jar.name} sha256={sha256_file(args.jar)} | {log.replace(chr(10), ' | ')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
