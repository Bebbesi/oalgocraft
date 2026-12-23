#!/usr/bin/env python3
"""Wave 2 Zero-Warnings Track 1: Supplementaries-Suite-26.4.jar patcher.

Fixes two live MC 26.4 / NeoForge 26.4.0.32-beta runtime ERROR sources in
``Supplementaries-Suite-26.4.jar`` (idempotent, deterministic, pure OW2 ASM 9.x):

1. ``AttachmentHolder: Failed to deserialize data attachment
   supplementaries:antique_ink`` (453x ERRORs during structure placement):
   - Legacy MC 1.21 / NeoForge 21.1 structure ``.nbt`` files (e.g.
     ``dungeons_arise``) store ``neoforge:attachments -> supplementaries:antique_ink``
     as a bare ``TAG_Byte`` (``0b``/``1b``) or legacy ``ForgeCaps`` ``{ink: 0b/1b}``.
   - NeoForge 26.4's ``TagValueInput.rawChildOrEmpty`` returns ``EmptyValueInput``
     when the tag is not a ``CompoundTag``, causing ``AttachmentType$Builder$1``
     (from ``Builder.serialize(MapCodec)``) to call ``Optional.orElseThrow`` and
     throw ``IllegalStateException`` on every sign.
   - Injects ``net.mehvahdjukaar.supplementaries.platform.OalgoAntiqueInkSerializer``
     (implementing ``IAttachmentSerializer<AntiquableAttachment>``) and switches
     ``CapabilityHandler.lambda$static$0()`` to ``Builder.serialize(IAttachmentSerializer)``:
     reads ``"antique_ink"`` (falling back to legacy ``"ink"``, defaulting cleanly
     to ``false`` on ``EmptyValueInput``) and writes ``"antique_ink"`` only when
     ``true`` (preserving exact 26.4 format without empty-attachment bloat).

2. ``[DH-World Gen Thread[0]/ERROR] [Supplementaries/]: Failed to get Road Sign
   Block Entity during generation. How did this happen?``:
   - Distant Horizons / SeedRenderer executes features against a lightweight
     in-memory ``WorldGenLevel`` that does not instantiate ``BlockGeneratorBlockTile``
     on ``setBlock``; ``RoadSignFeature`` logs an ERROR even though real-world
     chunk generation works normally.
   - Downgrades that single ``LOGGER.error(...)`` call in ``RoadSignFeature``
     to ``LOGGER.debug(...)``.

Exit codes:
  0 - patched (or already patched when ``--check``)
  1 - unpatched (``--check`` mode only)
  2 - invalid arguments / missing target / bytecode precondition mismatch
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)
TARGET_REL = pathlib.Path("merged-suites-v4") / "Supplementaries-Suite-26.4.jar"
CAP_ENTRY = "net/mehvahdjukaar/supplementaries/platform/CapabilityHandler.class"
SER_ENTRY = "net/mehvahdjukaar/supplementaries/platform/OalgoAntiqueInkSerializer.class"
ROAD_ENTRY = "net/mehvahdjukaar/supplementaries/common/worldgen/RoadSignFeature.class"

JAVA_TOOL_SRC = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;

public final class SuppWave2Zw1Asm {
    private static final String ANTIQUABLE_CLS =
        "net/mehvahdjukaar/supplementaries/platform/CapabilityHandler$AntiquableAttachment";
    private static final String SER_CLS =
        "net/mehvahdjukaar/supplementaries/platform/OalgoAntiqueInkSerializer";
    private static final String SER_DESC = "L" + SER_CLS + ";";
    private static final String IATTACH_SER =
        "net/neoforged/neoforge/attachment/IAttachmentSerializer";
    private static final String BUILDER_CLS =
        "net/neoforged/neoforge/attachment/AttachmentType$Builder";
    private static final String ROAD_ERR_MSG =
        "Failed to get Road Sign Block Entity during generation. How did this happen?";

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n.getOpcode() < 0)) {
            n = n.getNext();
        }
        return n;
    }

    private static byte[] emitSerializerClass() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(
            Opcodes.V21,
            Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER,
            SER_CLS,
            "Ljava/lang/Object;L" + IATTACH_SER + "<L" + ANTIQUABLE_CLS + ";>;",
            "java/lang/Object",
            new String[] { IATTACH_SER }
        );

        cw.visitField(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "INSTANCE",
            SER_DESC,
            null,
            null
        ).visitEnd();

        // private <init>()V
        MethodVisitor ctor = cw.visitMethod(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        ctor.visitCode();
        ctor.visitVarInsn(Opcodes.ALOAD, 0);
        ctor.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        ctor.visitInsn(Opcodes.RETURN);
        ctor.visitMaxs(1, 1);
        ctor.visitEnd();

        // static <clinit>()V
        MethodVisitor clinit = cw.visitMethod(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.visitCode();
        clinit.visitTypeInsn(Opcodes.NEW, SER_CLS);
        clinit.visitInsn(Opcodes.DUP);
        clinit.visitMethodInsn(Opcodes.INVOKESPECIAL, SER_CLS, "<init>", "()V", false);
        clinit.visitFieldInsn(Opcodes.PUTSTATIC, SER_CLS, "INSTANCE", SER_DESC);
        clinit.visitInsn(Opcodes.RETURN);
        clinit.visitMaxs(2, 0);
        clinit.visitEnd();

        // public AntiquableAttachment read(IAttachmentHolder, ValueInput)
        MethodVisitor read = cw.visitMethod(
            Opcodes.ACC_PUBLIC,
            "read",
            "(Lnet/neoforged/neoforge/attachment/IAttachmentHolder;"
                + "Lnet/minecraft/world/level/storage/ValueInput;)L" + ANTIQUABLE_CLS + ";",
            null,
            null
        );
        read.visitCode();
        Label doneLbl = new Label();
        read.visitVarInsn(Opcodes.ALOAD, 2);
        read.visitLdcInsn("antique_ink");
        read.visitInsn(Opcodes.ICONST_0);
        read.visitMethodInsn(
            Opcodes.INVOKEINTERFACE,
            "net/minecraft/world/level/storage/ValueInput",
            "getBooleanOr",
            "(Ljava/lang/String;Z)Z",
            true
        );
        read.visitVarInsn(Opcodes.ISTORE, 3);
        read.visitVarInsn(Opcodes.ILOAD, 3);
        read.visitJumpInsn(Opcodes.IFNE, doneLbl);
        read.visitVarInsn(Opcodes.ALOAD, 2);
        read.visitLdcInsn("ink");
        read.visitInsn(Opcodes.ICONST_0);
        read.visitMethodInsn(
            Opcodes.INVOKEINTERFACE,
            "net/minecraft/world/level/storage/ValueInput",
            "getBooleanOr",
            "(Ljava/lang/String;Z)Z",
            true
        );
        read.visitVarInsn(Opcodes.ISTORE, 3);
        read.visitLabel(doneLbl);
        read.visitFrame(Opcodes.F_APPEND, 1, new Object[] { Opcodes.INTEGER }, 0, null);
        read.visitTypeInsn(Opcodes.NEW, ANTIQUABLE_CLS);
        read.visitInsn(Opcodes.DUP);
        read.visitVarInsn(Opcodes.ILOAD, 3);
        read.visitMethodInsn(Opcodes.INVOKESPECIAL, ANTIQUABLE_CLS, "<init>", "(Z)V", false);
        read.visitInsn(Opcodes.ARETURN);
        read.visitMaxs(0, 0);
        read.visitEnd();

        // bridge Object read(IAttachmentHolder, ValueInput)
        MethodVisitor readBridge = cw.visitMethod(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_BRIDGE | Opcodes.ACC_SYNTHETIC,
            "read",
            "(Lnet/neoforged/neoforge/attachment/IAttachmentHolder;"
                + "Lnet/minecraft/world/level/storage/ValueInput;)Ljava/lang/Object;",
            null,
            null
        );
        readBridge.visitCode();
        readBridge.visitVarInsn(Opcodes.ALOAD, 0);
        readBridge.visitVarInsn(Opcodes.ALOAD, 1);
        readBridge.visitVarInsn(Opcodes.ALOAD, 2);
        readBridge.visitMethodInsn(
            Opcodes.INVOKEVIRTUAL,
            SER_CLS,
            "read",
            "(Lnet/neoforged/neoforge/attachment/IAttachmentHolder;"
                + "Lnet/minecraft/world/level/storage/ValueInput;)L" + ANTIQUABLE_CLS + ";",
            false
        );
        readBridge.visitInsn(Opcodes.ARETURN);
        readBridge.visitMaxs(0, 0);
        readBridge.visitEnd();

        // public boolean write(AntiquableAttachment, ValueOutput)
        MethodVisitor write = cw.visitMethod(
            Opcodes.ACC_PUBLIC,
            "write",
            "(L" + ANTIQUABLE_CLS + ";Lnet/minecraft/world/level/storage/ValueOutput;)Z",
            null,
            null
        );
        write.visitCode();
        Label skipLbl = new Label();
        write.visitVarInsn(Opcodes.ALOAD, 1);
        write.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ANTIQUABLE_CLS, "supplementaries$isAntique", "()Z", false);
        write.visitJumpInsn(Opcodes.IFEQ, skipLbl);
        write.visitVarInsn(Opcodes.ALOAD, 2);
        write.visitLdcInsn("antique_ink");
        write.visitInsn(Opcodes.ICONST_1);
        write.visitMethodInsn(
            Opcodes.INVOKEINTERFACE,
            "net/minecraft/world/level/storage/ValueOutput",
            "putBoolean",
            "(Ljava/lang/String;Z)V",
            true
        );
        write.visitInsn(Opcodes.ICONST_1);
        write.visitInsn(Opcodes.IRETURN);
        write.visitLabel(skipLbl);
        write.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
        write.visitInsn(Opcodes.ICONST_0);
        write.visitInsn(Opcodes.IRETURN);
        write.visitMaxs(0, 0);
        write.visitEnd();

        // bridge boolean write(Object, ValueOutput)
        MethodVisitor writeBridge = cw.visitMethod(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_BRIDGE | Opcodes.ACC_SYNTHETIC,
            "write",
            "(Ljava/lang/Object;Lnet/minecraft/world/level/storage/ValueOutput;)Z",
            null,
            null
        );
        writeBridge.visitCode();
        writeBridge.visitVarInsn(Opcodes.ALOAD, 0);
        writeBridge.visitVarInsn(Opcodes.ALOAD, 1);
        writeBridge.visitTypeInsn(Opcodes.CHECKCAST, ANTIQUABLE_CLS);
        writeBridge.visitVarInsn(Opcodes.ALOAD, 2);
        writeBridge.visitMethodInsn(
            Opcodes.INVOKEVIRTUAL,
            SER_CLS,
            "write",
            "(L" + ANTIQUABLE_CLS + ";Lnet/minecraft/world/level/storage/ValueOutput;)Z",
            false
        );
        writeBridge.visitInsn(Opcodes.IRETURN);
        writeBridge.visitMaxs(0, 0);
        writeBridge.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    private static int inspectOrPatchCapabilityHandler(byte[] inBytes, Path outPath, boolean apply)
            throws IOException {
        ClassReader cr = new ClassReader(inBytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        int origMatches = 0;
        int patchedMatches = 0;

        for (MethodNode mn : (List<MethodNode>) cn.methods) {
            if (!"()Lnet/neoforged/neoforge/attachment/AttachmentType;".equals(mn.desc)) {
                continue;
            }
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                // Check already-patched pattern:
                // GETSTATIC OalgoAntiqueInkSerializer.INSTANCE
                // INVOKEVIRTUAL AttachmentType$Builder.serialize(IAttachmentSerializer)
                if (n instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETSTATIC
                        && SER_CLS.equals(fi.owner)
                        && "INSTANCE".equals(fi.name)
                        && SER_DESC.equals(fi.desc)) {
                    AbstractInsnNode n1 = nextReal(n.getNext());
                    if (n1 instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && BUILDER_CLS.equals(mi.owner)
                            && "serialize".equals(mi.name)
                            && ("(L" + IATTACH_SER + ";)L" + BUILDER_CLS + ";").equals(mi.desc)) {
                        patchedMatches++;
                    }
                }

                // Check original pattern:
                // GETSTATIC AntiquableAttachment.CODEC
                // LDC "antique_ink"
                // NEW AntiquableAttachment
                // DUP
                // ICONST_0
                // INVOKESPECIAL AntiquableAttachment.<init>(Z)V
                // INVOKEINTERFACE Codec.lenientOptionalFieldOf(String, Object)MapCodec
                // INVOKEVIRTUAL AttachmentType$Builder.serialize(MapCodec)Builder
                if (n instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETSTATIC
                        && ANTIQUABLE_CLS.equals(fi.owner)
                        && "CODEC".equals(fi.name)) {
                    AbstractInsnNode a1 = nextReal(n.getNext());
                    AbstractInsnNode a2 = a1 != null ? nextReal(a1.getNext()) : null;
                    AbstractInsnNode a3 = a2 != null ? nextReal(a2.getNext()) : null;
                    AbstractInsnNode a4 = a3 != null ? nextReal(a3.getNext()) : null;
                    AbstractInsnNode a5 = a4 != null ? nextReal(a4.getNext()) : null;
                    AbstractInsnNode a6 = a5 != null ? nextReal(a5.getNext()) : null;
                    AbstractInsnNode a7 = a6 != null ? nextReal(a6.getNext()) : null;
                    if (a1 instanceof LdcInsnNode ldc && "antique_ink".equals(ldc.cst)
                            && a2 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ANTIQUABLE_CLS.equals(ti.desc)
                            && a3 instanceof InsnNode && a3.getOpcode() == Opcodes.DUP
                            && a4 instanceof InsnNode && a4.getOpcode() == Opcodes.ICONST_0
                            && a5 instanceof MethodInsnNode initCall && initCall.getOpcode() == Opcodes.INVOKESPECIAL
                                && ANTIQUABLE_CLS.equals(initCall.owner) && "<init>".equals(initCall.name) && "(Z)V".equals(initCall.desc)
                            && a6 instanceof MethodInsnNode optCall && optCall.getOpcode() == Opcodes.INVOKEINTERFACE
                                && "lenientOptionalFieldOf".equals(optCall.name)
                            && a7 instanceof MethodInsnNode serCall && serCall.getOpcode() == Opcodes.INVOKEVIRTUAL
                                && BUILDER_CLS.equals(serCall.owner) && "serialize".equals(serCall.name)
                                && ("(Lcom/mojang/serialization/MapCodec;)L" + BUILDER_CLS + ";").equals(serCall.desc)) {
                        origMatches++;
                        if (apply) {
                            InsnList rep = new InsnList();
                            rep.add(new FieldInsnNode(Opcodes.GETSTATIC, SER_CLS, "INSTANCE", SER_DESC));
                            rep.add(new MethodInsnNode(
                                Opcodes.INVOKEVIRTUAL,
                                BUILDER_CLS,
                                "serialize",
                                "(L" + IATTACH_SER + ";)L" + BUILDER_CLS + ";",
                                false
                            ));
                            AbstractInsnNode lastRep = rep.getLast();
                            mn.instructions.insertBefore(n, rep);
                            AbstractInsnNode[] toDel = { n, a1, a2, a3, a4, a5, a6, a7 };
                            for (AbstractInsnNode d : toDel) {
                                mn.instructions.remove(d);
                            }
                            n = lastRep;
                        }
                    }
                }
            }
        }

        if (origMatches == 0 && patchedMatches == 1) {
            return 0; // already patched
        }
        if (origMatches == 1 && patchedMatches == 0) {
            if (apply) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Files.write(outPath, cw.toByteArray());
            }
            return 1; // needs patch (or patched now)
        }
        System.err.println("CapabilityHandler precondition mismatch: orig=" + origMatches + " patched=" + patchedMatches);
        return 2;
    }

    private static int inspectOrPatchRoadSign(byte[] inBytes, Path outPath, boolean apply)
            throws IOException {
        ClassReader cr = new ClassReader(inBytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        int origMatches = 0;
        int patchedMatches = 0;

        for (MethodNode mn : (List<MethodNode>) cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && ROAD_ERR_MSG.equals(ldc.cst)) {
                    AbstractInsnNode nxt = nextReal(n.getNext());
                    if (nxt instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                            && "org/apache/logging/log4j/Logger".equals(mi.owner)
                            && "(Ljava/lang/String;)V".equals(mi.desc)) {
                        if ("error".equals(mi.name)) {
                            origMatches++;
                            if (apply) {
                                mi.name = "debug";
                            }
                        } else if ("debug".equals(mi.name)) {
                            patchedMatches++;
                        }
                    }
                }
            }
        }

        if (origMatches == 0 && patchedMatches == 1) {
            return 0; // already patched
        }
        if (origMatches == 1 && patchedMatches == 0) {
            if (apply) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Files.write(outPath, cw.toByteArray());
            }
            return 1;
        }
        System.err.println("RoadSignFeature precondition mismatch: orig=" + origMatches + " patched=" + patchedMatches);
        return 2;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 5) {
            System.err.println("Usage: SuppWave2Zw1Asm <check|apply> <capIn> <roadIn> <outDir> <hasSer:0|1>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.exit(2);
        }
        byte[] capIn = Files.readAllBytes(Path.of(args[1]));
        byte[] roadIn = Files.readAllBytes(Path.of(args[2]));
        Path outDir = Path.of(args[3]);
        boolean hasSer = "1".equals(args[4]);

        int capRc = inspectOrPatchCapabilityHandler(capIn, outDir.resolve("CapabilityHandler.class"), apply);
        int roadRc = inspectOrPatchRoadSign(roadIn, outDir.resolve("RoadSignFeature.class"), apply);
        if (capRc == 2 || roadRc == 2) {
            System.exit(2);
        }

        byte[] serBytes = emitSerializerClass();
        boolean serMatches = false;
        if (hasSer) {
            byte[] existingSer = Files.readAllBytes(outDir.resolve("ExistingSer.class"));
            serMatches = java.util.Arrays.equals(existingSer, serBytes);
            if (!serMatches && capRc == 0) {
                System.err.println("OalgoAntiqueInkSerializer bytecode mismatch vs expected");
                System.exit(2);
            }
        } else if (capRc == 0) {
            System.err.println("CapabilityHandler references OalgoAntiqueInkSerializer but class is missing");
            System.exit(2);
        }

        if (capRc == 0 && roadRc == 0 && serMatches) {
            System.out.println("STATE=ALREADY_PATCHED");
            System.exit(0);
        }
        if (!apply) {
            System.out.println("STATE=NEEDS_PATCH cap=" + capRc + " road=" + roadRc + " ser=" + serMatches);
            System.exit(1);
        }
        Files.write(outDir.resolve("OalgoAntiqueInkSerializer.class"), serBytes);
        System.out.println("STATE=PATCHED cap=" + capRc + " road=" + roadRc);
        System.exit(0);
    }
}
"""


def find_java_bin(tool: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = pathlib.Path(java_home) / "bin" / f"{tool}{ext}"
        if cand.is_file():
            return str(cand)
    found = shutil.which(tool)
    if found:
        return found
    raise RuntimeError(f"Could not find {tool} (set JAVA_HOME or PATH)")


def find_asm_jars(asm_dir: pathlib.Path | None) -> list[pathlib.Path]:
    candidates: list[pathlib.Path] = []
    if asm_dir is not None:
        candidates.append(asm_dir)
    env_dir = os.environ.get("OALGOCRAFT_ASM_DIR")
    if env_dir:
        candidates.append(pathlib.Path(env_dir))
    home = pathlib.Path.home()
    candidates.extend([
        home / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm",
        home / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ])
    for root in candidates:
        if not root.exists():
            continue
        found = {}
        for mod in ("asm", "asm-tree", "asm-commons", "asm-util"):
            matches = sorted(root.rglob(f"{mod}-9.*.jar"), reverse=True)
            matches = [m for m in matches if "-sources" not in m.name and "-javadoc" not in m.name]
            if matches:
                found[mod] = matches[0]
        if "asm" in found and "asm-tree" in found:
            return list(found.values())
    raise RuntimeError("Could not locate OW2 ASM 9.x jars (pass --asm-dir or set OALGOCRAFT_ASM_DIR)")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_jar(path_arg: pathlib.Path) -> pathlib.Path:
    if path_arg.is_file():
        return path_arg
    cand = path_arg / TARGET_REL
    if cand.is_file():
        return cand
    cand2 = path_arg / TARGET_REL.name
    if cand2.is_file():
        return cand2
    raise FileNotFoundError(f"Supplementaries-Suite-26.4.jar not found under {path_arg}")


def rewrite_jar(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    written: set[str] = set()
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
        for info in zin.infolist():
            name = info.filename
            if name in replacements:
                data = replacements[name]
                written.add(name)
            else:
                data = zin.read(name)
            out_info = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
            out_info.external_attr = info.external_attr
            if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                out_info.compress_type = zipfile.ZIP_STORED
            elif info.is_dir():
                out_info.compress_type = zipfile.ZIP_STORED
            else:
                out_info.compress_type = zipfile.ZIP_DEFLATED
            zout.writestr(out_info, data)
        for name in sorted(replacements):
            if name in written:
                continue
            out_info = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
            out_info.compress_type = zipfile.ZIP_DEFLATED
            zout.writestr(out_info, replacements[name])
    os.replace(tmp_path, jar_path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", help="Path to Supplementaries-Suite-26.4.jar or build root directory")
    parser.add_argument("--check", action="store_true", help="Check whether patched (0=patched, 1=needs patch, 2=mismatch)")
    parser.add_argument("--asm-dir", type=pathlib.Path, default=None, help="Directory containing OW2 ASM 9.x jars")
    args = parser.parse_args(argv)

    try:
        jar_path = resolve_jar(pathlib.Path(args.target))
    except FileNotFoundError as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2

    try:
        javac = find_java_bin("javac")
        java = find_java_bin("java")
        asm_jars = find_asm_jars(args.asm_dir)
    except RuntimeError as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if CAP_ENTRY not in names or ROAD_ENTRY not in names:
            print(f"[error] Required Supplementaries classes missing in {jar_path}", file=sys.stderr)
            return 2
        cap_bytes = zf.read(CAP_ENTRY)
        road_bytes = zf.read(ROAD_ENTRY)
        ser_bytes = zf.read(SER_ENTRY) if SER_ENTRY in names else None

    with tempfile.TemporaryDirectory(prefix="supp_zw1_") as td_str:
        td = pathlib.Path(td_str)
        java_file = td / "SuppWave2Zw1Asm.java"
        java_file.write_text(JAVA_TOOL_SRC, encoding="utf-8", newline="\n")
        cap_in = td / "CapIn.class"
        road_in = td / "RoadIn.class"
        cap_in.write_bytes(cap_bytes)
        road_in.write_bytes(road_bytes)
        out_dir = td / "out"
        out_dir.mkdir()
        if ser_bytes is not None:
            (out_dir / "ExistingSer.class").write_bytes(ser_bytes)

        cp = os.pathsep.join([str(td), *[str(j) for j in asm_jars]])
        comp = subprocess.run([javac, "--release", "21", "-cp", cp, str(java_file)], capture_output=True, text=True)
        if comp.returncode != 0:
            print(comp.stderr, file=sys.stderr)
            return 2

        mode = "check" if args.check else "apply"
        run = subprocess.run(
            [java, "-cp", cp, "SuppWave2Zw1Asm", mode, str(cap_in), str(road_in), str(out_dir), "1" if ser_bytes is not None else "0"],
            capture_output=True,
            text=True,
        )
        if run.stdout.strip():
            print(run.stdout.strip())
        if run.stderr.strip():
            print(run.stderr.strip(), file=sys.stderr)
        if run.returncode != 0:
            return run.returncode
        if args.check:
            return 0
        if "STATE=ALREADY_PATCHED" in run.stdout:
            print(f"[ok] Already patched: {jar_path} ({jar_path.stat().st_size:,} B) sha256={sha256_file(jar_path)}")
            return 0

        replacements: dict[str, bytes] = {}
        cap_out = out_dir / "CapabilityHandler.class"
        road_out = out_dir / "RoadSignFeature.class"
        ser_out = out_dir / "OalgoAntiqueInkSerializer.class"
        if cap_out.is_file():
            replacements[CAP_ENTRY] = cap_out.read_bytes()
        if road_out.is_file():
            replacements[ROAD_ENTRY] = road_out.read_bytes()
        if ser_out.is_file():
            replacements[SER_ENTRY] = ser_out.read_bytes()
        if not replacements:
            print("[error] Expected patched class outputs but none produced", file=sys.stderr)
            return 2

        rewrite_jar(jar_path, replacements)
        print(
            f"[patched] {jar_path} ({jar_path.stat().st_size:,} B) "
            f"entries={len(replacements)} sha256={sha256_file(jar_path)}"
        )
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
