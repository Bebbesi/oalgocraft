#!/usr/bin/env python3
"""
Dual-target OW2 ASM 9.x patcher for #2906 / #2924 Phase 1 Cold-Boot Killers:
1. TwilightForest-Suite-26.4.jar:
   - Inner JiJ META-INF/jarjar/twilightforest.asm-4.12.jar (preserved ZIP_STORED):
     twilightforest/asm/ASMUtil.named(String): caches ProcessorName in a
     ConcurrentHashMap, eliminating 2M+ regex Pattern validations during JVM
     classloading (269/394 JFR Phase 1 samples = ~6-9% of cold boot!).
   - twilightforest/block/WallPillarBlock.getShape: caches the 192 possible
     (AXIS * 6 boolean) VoxelShapes in a static VoxelShape[192] array (29 JFR
     Phase 1 samples).
2. StorageNetwork-Suite-26.4.jar:
   - com/lothrazar/storagenetwork/block/cable/ShapeBuilder.createShape: caches
     the 64 possible (6 boolean direction) VoxelShapes in a static VoxelShape[64]
     array and avoids double state.getValue() in shapeConnects (153 JFR Phase 1
     samples = 3.4% of cold boot!).

Uses OW2 ASM 9.x ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS with
explicit F_FULL FrameNodes (never COMPUTE_FRAMES). Deterministic & idempotent.
"""

from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TF_JIJ_ENTRY = "META-INF/jarjar/twilightforest.asm-4.12.jar"
TF_ASM_UTIL = "twilightforest/asm/ASMUtil.class"
TF_WALL_PILLAR = "twilightforest/block/WallPillarBlock.class"
SSN_SHAPE_BUILDER = "com/lothrazar/storagenetwork/block/cable/ShapeBuilder.class"

ASM_PATCHER_JAVA = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;

public final class Phase1BootTfSsnAsm {
    private static final String TF_ASM = "twilightforest/asm/ASMUtil";
    private static final String PROC_NAME = "net/neoforged/neoforgespi/transformation/ProcessorName";
    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";

    private static final String TF_WP = "twilightforest/block/WallPillarBlock";
    private static final String VOXEL_SHAPE = "net/minecraft/world/phys/shapes/VoxelShape";
    private static final String VOXEL_SHAPE_ARR = "[Lnet/minecraft/world/phys/shapes/VoxelShape;";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String PROPERTY = "net/minecraft/world/level/block/state/properties/Property";
    private static final String ENUM_PROP = "net/minecraft/world/level/block/state/properties/EnumProperty";
    private static final String BOOL_PROP = "net/minecraft/world/level/block/state/properties/BooleanProperty";
    private static final String AXIS = "net/minecraft/core/Direction$Axis";
    private static final String GET_SHAPE_DESC =
            "(Lnet/minecraft/world/level/block/state/BlockState;"
            + "Lnet/minecraft/world/level/BlockGetter;"
            + "Lnet/minecraft/core/BlockPos;"
            + "Lnet/minecraft/world/phys/shapes/CollisionContext;)"
            + "Lnet/minecraft/world/phys/shapes/VoxelShape;";

    private static final String SSN_SB = "com/lothrazar/storagenetwork/block/cable/ShapeBuilder";
    private static final String SSN_CABLE = "com/lothrazar/storagenetwork/block/cable/BlockCable";
    private static final String SSN_CONN = "com/lothrazar/storagenetwork/api/EnumConnectType";

    public static void main(String[] args) throws Exception {
        String kind = args[0]; // "tf_asm", "tf_wp", "ssn"
        String mode = args[1]; // "check" or "apply"
        Path inPath = Path.of(args[2]);
        Path outPath = args.length > 3 ? Path.of(args[3]) : null;

        ClassReader cr = new ClassReader(Files.readAllBytes(inPath));
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        switch (kind) {
            case "tf_asm" -> handleTfAsm(cn, mode, outPath);
            case "tf_wp" -> handleTfWallPillar(cn, mode, outPath);
            case "ssn" -> handleSsnShapeBuilder(cn, mode, outPath);
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        }
    }

    private static void handleTfAsm(ClassNode cn, String mode, Path outPath) throws Exception {
        boolean patched = cn.fields.stream().anyMatch(f -> "OALGO$NAME_CACHE".equals(f.name));
        if ("check".equals(mode)) {
            System.out.println(patched ? "PATCHED" : "UNPATCHED");
            return;
        }
        if (patched) {
            System.out.println("ALREADY_PATCHED");
            return;
        }

        MethodNode named = null;
        for (MethodNode m : cn.methods) {
            if ("named".equals(m.name) && ("(Ljava/lang/String;)L" + PROC_NAME + ";").equals(m.desc)) {
                named = m;
                break;
            }
        }
        if (named == null) {
            throw new IllegalStateException("named(String) not found in " + TF_ASM);
        }

        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "OALGO$NAME_CACHE",
                "L" + CHM + ";",
                null,
                null
        ));

        // Add or append to <clinit>
        MethodNode clinit = null;
        for (MethodNode m : cn.methods) {
            if ("<clinit>".equals(m.name) && "()V".equals(m.desc)) {
                clinit = m;
                break;
            }
        }
        InsnList initCache = new InsnList();
        initCache.add(new TypeInsnNode(Opcodes.NEW, CHM));
        initCache.add(new InsnNode(Opcodes.DUP));
        initCache.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "()V", false));
        initCache.add(new FieldInsnNode(Opcodes.PUTSTATIC, TF_ASM, "OALGO$NAME_CACHE", "L" + CHM + ";"));
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(initCache);
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        } else {
            clinit.instructions.insert(initCache);
        }

        // Rewrite named(String name)
        named.instructions.clear();
        named.tryCatchBlocks.clear();
        named.localVariables = null;
        InsnList ins = named.instructions;
        LabelNode hit = new LabelNode();

        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, TF_ASM, "OALGO$NAME_CACHE", "L" + CHM + ";"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, PROC_NAME));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, hit));

        ins.add(new TypeInsnNode(Opcodes.NEW, PROC_NAME));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new LdcInsnNode("twilightforest"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, PROC_NAME, "<init>", "(Ljava/lang/String;Ljava/lang/String;)V", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, TF_ASM, "OALGO$NAME_CACHE", "L" + CHM + ";"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        ins.add(new InsnNode(Opcodes.POP));

        ins.add(hit);
        ins.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/String", PROC_NAME}, 0, new Object[0]));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new InsnNode(Opcodes.ARETURN));

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
        System.out.println("PATCHED_OK");
    }

    private static void handleTfWallPillar(ClassNode cn, String mode, Path outPath) throws Exception {
        boolean patched = cn.fields.stream().anyMatch(f -> "OALGO$SHAPE_CACHE".equals(f.name));
        if ("check".equals(mode)) {
            System.out.println(patched ? "PATCHED" : "UNPATCHED");
            return;
        }
        if (patched) {
            System.out.println("ALREADY_PATCHED");
            return;
        }

        MethodNode origGetShape = null;
        for (MethodNode m : cn.methods) {
            if ("getShape".equals(m.name) && GET_SHAPE_DESC.equals(m.desc)) {
                origGetShape = m;
                break;
            }
        }
        if (origGetShape == null) {
            throw new IllegalStateException("getShape not found in " + TF_WP);
        }

        // Rename original getShape to private oalgo$origGetShape
        origGetShape.name = "oalgo$origGetShape";
        origGetShape.access = (origGetShape.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PRIVATE;

        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "OALGO$SHAPE_CACHE",
                VOXEL_SHAPE_ARR,
                null,
                null
        ));

        MethodNode clinit = null;
        for (MethodNode m : cn.methods) {
            if ("<clinit>".equals(m.name) && "()V".equals(m.desc)) {
                clinit = m;
                break;
            }
        }
        if (clinit == null) {
            throw new IllegalStateException("<clinit> not found in " + TF_WP);
        }
        InsnList initArr = new InsnList();
        initArr.add(new IntInsnNode(Opcodes.SIPUSH, 192));
        initArr.add(new TypeInsnNode(Opcodes.ANEWARRAY, VOXEL_SHAPE));
        initArr.add(new FieldInsnNode(Opcodes.PUTSTATIC, TF_WP, "OALGO$SHAPE_CACHE", VOXEL_SHAPE_ARR));
        clinit.instructions.insert(initArr);

        MethodNode wrapper = new MethodNode(Opcodes.ACC_PUBLIC, "getShape", GET_SHAPE_DESC, null, null);
        InsnList wi = wrapper.instructions;
        Object[] baseLocals = new Object[]{
                TF_WP,
                BLOCK_STATE,
                "net/minecraft/world/level/BlockGetter",
                "net/minecraft/core/BlockPos",
                "net/minecraft/world/phys/shapes/CollisionContext",
                Opcodes.INTEGER
        };

        // int idx = ((Direction.Axis) state.getValue(AXIS)).ordinal() * 64;
        wi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wi.add(new FieldInsnNode(Opcodes.GETSTATIC, TF_WP, "AXIS", "L" + ENUM_PROP + ";"));
        wi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(L" + PROPERTY + ";)Ljava/lang/Comparable;", false));
        wi.add(new TypeInsnNode(Opcodes.CHECKCAST, AXIS));
        wi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AXIS, "ordinal", "()I", false));
        wi.add(new IntInsnNode(Opcodes.BIPUSH, 6));
        wi.add(new InsnNode(Opcodes.ISHL));
        wi.add(new VarInsnNode(Opcodes.ISTORE, 5));

        String[] dirs = {"DOWN", "UP", "NORTH", "SOUTH", "WEST", "EAST"};
        for (int bit = 0; bit < dirs.length; bit++) {
            LabelNode nextBit = new LabelNode();
            wi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            wi.add(new FieldInsnNode(Opcodes.GETSTATIC, TF_WP, dirs[bit], "L" + BOOL_PROP + ";"));
            wi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(L" + PROPERTY + ";)Ljava/lang/Comparable;", false));
            wi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
            wi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            wi.add(new JumpInsnNode(Opcodes.IFEQ, nextBit));
            wi.add(new VarInsnNode(Opcodes.ILOAD, 5));
            wi.add(new IntInsnNode(Opcodes.BIPUSH, 1 << bit));
            wi.add(new InsnNode(Opcodes.IOR));
            wi.add(new VarInsnNode(Opcodes.ISTORE, 5));
            wi.add(nextBit);
            wi.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[0]));
        }

        LabelNode hit = new LabelNode();
        Object[] hitLocals = new Object[]{
                TF_WP,
                BLOCK_STATE,
                "net/minecraft/world/level/BlockGetter",
                "net/minecraft/core/BlockPos",
                "net/minecraft/world/phys/shapes/CollisionContext",
                Opcodes.INTEGER,
                VOXEL_SHAPE
        };
        wi.add(new FieldInsnNode(Opcodes.GETSTATIC, TF_WP, "OALGO$SHAPE_CACHE", VOXEL_SHAPE_ARR));
        wi.add(new VarInsnNode(Opcodes.ILOAD, 5));
        wi.add(new InsnNode(Opcodes.AALOAD));
        wi.add(new VarInsnNode(Opcodes.ASTORE, 6));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        wi.add(new JumpInsnNode(Opcodes.IFNONNULL, hit));

        wi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        wi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, TF_WP, "oalgo$origGetShape", GET_SHAPE_DESC, false));
        wi.add(new VarInsnNode(Opcodes.ASTORE, 6));
        wi.add(new FieldInsnNode(Opcodes.GETSTATIC, TF_WP, "OALGO$SHAPE_CACHE", VOXEL_SHAPE_ARR));
        wi.add(new VarInsnNode(Opcodes.ILOAD, 5));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        wi.add(new InsnNode(Opcodes.AASTORE));

        wi.add(hit);
        wi.add(new FrameNode(Opcodes.F_FULL, hitLocals.length, hitLocals, 0, new Object[0]));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        wi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(wrapper);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
        System.out.println("PATCHED_OK");
    }

    private static void handleSsnShapeBuilder(ClassNode cn, String mode, Path outPath) throws Exception {
        boolean patched = cn.fields.stream().anyMatch(f -> "OALGO$SHAPE_CACHE".equals(f.name));
        if ("check".equals(mode)) {
            System.out.println(patched ? "PATCHED" : "UNPATCHED");
            return;
        }
        if (patched) {
            System.out.println("ALREADY_PATCHED");
            return;
        }

        MethodNode origCreate = null;
        MethodNode shapeConnects = null;
        MethodNode clinit = null;
        for (MethodNode m : cn.methods) {
            if ("createShape".equals(m.name) && ("(L" + BLOCK_STATE + ";)L" + VOXEL_SHAPE + ";").equals(m.desc)) {
                origCreate = m;
            } else if ("shapeConnects".equals(m.name)) {
                shapeConnects = m;
            } else if ("<clinit>".equals(m.name) && "()V".equals(m.desc)) {
                clinit = m;
            }
        }
        if (origCreate == null || shapeConnects == null || clinit == null) {
            throw new IllegalStateException("Expected methods not found in " + SSN_SB);
        }

        // Rename createShape -> private static oalgo$origCreateShape
        origCreate.name = "oalgo$origCreateShape";
        origCreate.access = (origCreate.access & ~Opcodes.ACC_PUBLIC) | Opcodes.ACC_PRIVATE;

        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "OALGO$SHAPE_CACHE",
                VOXEL_SHAPE_ARR,
                null,
                null
        ));

        InsnList initArr = new InsnList();
        initArr.add(new IntInsnNode(Opcodes.BIPUSH, 64));
        initArr.add(new TypeInsnNode(Opcodes.ANEWARRAY, VOXEL_SHAPE));
        initArr.add(new FieldInsnNode(Opcodes.PUTSTATIC, SSN_SB, "OALGO$SHAPE_CACHE", VOXEL_SHAPE_ARR));
        clinit.instructions.insert(initArr);

        // Optimize shapeConnects(BlockState, EnumProperty) to call getValue ONCE and compare by reference
        shapeConnects.instructions.clear();
        shapeConnects.tryCatchBlocks.clear();
        shapeConnects.localVariables = null;
        InsnList sc = shapeConnects.instructions;
        LabelNode retTrue = new LabelNode();
        Object[] scLocals = new Object[]{BLOCK_STATE, ENUM_PROP, "java/lang/Object"};
        sc.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sc.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sc.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(L" + PROPERTY + ";)Ljava/lang/Comparable;", false));
        sc.add(new VarInsnNode(Opcodes.ASTORE, 2));
        sc.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sc.add(new FieldInsnNode(Opcodes.GETSTATIC, SSN_CONN, "CABLE", "L" + SSN_CONN + ";"));
        sc.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, retTrue));
        sc.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sc.add(new FieldInsnNode(Opcodes.GETSTATIC, SSN_CONN, "INVENTORY", "L" + SSN_CONN + ";"));
        sc.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, retTrue));
        sc.add(new InsnNode(Opcodes.ICONST_0));
        sc.add(new InsnNode(Opcodes.IRETURN));
        sc.add(retTrue);
        sc.add(new FrameNode(Opcodes.F_FULL, scLocals.length, scLocals, 0, new Object[0]));
        sc.add(new InsnNode(Opcodes.ICONST_1));
        sc.add(new InsnNode(Opcodes.IRETURN));

        // Add cached public static VoxelShape createShape(BlockState)
        MethodNode wrapper = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "createShape",
                "(L" + BLOCK_STATE + ";)L" + VOXEL_SHAPE + ";",
                null,
                null
        );
        InsnList wi = wrapper.instructions;
        Object[] maskLocals = new Object[]{BLOCK_STATE, Opcodes.INTEGER};
        wi.add(new InsnNode(Opcodes.ICONST_0));
        wi.add(new VarInsnNode(Opcodes.ISTORE, 1));

        String[] dirs = {"UP", "DOWN", "WEST", "EAST", "NORTH", "SOUTH"};
        for (int bit = 0; bit < dirs.length; bit++) {
            LabelNode nextBit = new LabelNode();
            wi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            wi.add(new FieldInsnNode(Opcodes.GETSTATIC, SSN_CABLE, dirs[bit], "L" + ENUM_PROP + ";"));
            wi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SSN_SB, "shapeConnects", "(L" + BLOCK_STATE + ";L" + ENUM_PROP + ";)Z", false));
            wi.add(new JumpInsnNode(Opcodes.IFEQ, nextBit));
            wi.add(new VarInsnNode(Opcodes.ILOAD, 1));
            wi.add(new IntInsnNode(Opcodes.BIPUSH, 1 << bit));
            wi.add(new InsnNode(Opcodes.IOR));
            wi.add(new VarInsnNode(Opcodes.ISTORE, 1));
            wi.add(nextBit);
            wi.add(new FrameNode(Opcodes.F_FULL, maskLocals.length, maskLocals, 0, new Object[0]));
        }

        LabelNode hit = new LabelNode();
        Object[] hitLocals = new Object[]{BLOCK_STATE, Opcodes.INTEGER, VOXEL_SHAPE};
        wi.add(new FieldInsnNode(Opcodes.GETSTATIC, SSN_SB, "OALGO$SHAPE_CACHE", VOXEL_SHAPE_ARR));
        wi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        wi.add(new InsnNode(Opcodes.AALOAD));
        wi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wi.add(new JumpInsnNode(Opcodes.IFNONNULL, hit));

        wi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SSN_SB, "oalgo$origCreateShape", "(L" + BLOCK_STATE + ";)L" + VOXEL_SHAPE + ";", false));
        wi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        wi.add(new FieldInsnNode(Opcodes.GETSTATIC, SSN_SB, "OALGO$SHAPE_CACHE", VOXEL_SHAPE_ARR));
        wi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wi.add(new InsnNode(Opcodes.AASTORE));

        wi.add(hit);
        wi.add(new FrameNode(Opcodes.F_FULL, hitLocals.length, hitLocals, 0, new Object[0]));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(wrapper);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
        System.out.println("PATCHED_OK");
    }
}
'''


def _find_jdk() -> tuple[str, str]:
    candidates = [
        Path(os.environ.get("JAVA_HOME", "")) if os.environ.get("JAVA_HOME") else None,
        Path(r"C:\oalgocraft\_build\jdk25"),
    ]
    for base in candidates:
        if base and (base / "bin" / "javac.exe").exists():
            return str(base / "bin" / "javac.exe"), str(base / "bin" / "java.exe")
        if base and (base / "bin" / "javac").exists():
            return str(base / "bin" / "javac"), str(base / "bin" / "java")
    javac = shutil.which("javac")
    java = shutil.which("java")
    if javac and java:
        return javac, java
    raise RuntimeError("JDK not found")


def _find_asm_cp() -> str:
    env_cp = os.environ.get("OALGO_ASM_CP")
    if env_cp:
        return env_cp
    for root in (Path(r"C:\oalgocraft\_build\asm-libs"), Path(r"C:\oalgocraft\_build\asm"), Path(r"C:\oalgocraft\_tools\asm")):
        if root.exists():
            jars = sorted(str(p) for p in root.glob("asm*.jar"))
            if len(jars) >= 2:
                return os.pathsep.join(jars)
    gradle_cache = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    if gradle_cache.exists():
        needed = []
        for art in ("asm", "asm-tree", "asm-commons", "asm-util"):
            matches = sorted((gradle_cache / art).rglob(f"{art}-9.*.jar"))
            if matches:
                needed.append(str(matches[-1]))
        if len(needed) >= 2:
            return os.pathsep.join(needed)
    raise RuntimeError("OW2 ASM 9.x JARs not found")


def _compile_helper(tmp: Path, javac: str, asm_cp: str) -> None:
    src = tmp / "Phase1BootTfSsnAsm.java"
    src.write_text(ASM_PATCHER_JAVA, encoding="utf-8")
    res = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}\n{res.stdout}")


def _run_asm(java: str, cp: str, kind: str, mode: str, raw: bytes, tmp: Path) -> tuple[str, bytes | None]:
    in_p = tmp / f"{kind}_in.class"
    out_p = tmp / f"{kind}_out.class"
    in_p.write_bytes(raw)
    res = subprocess.run(
        [java, "-cp", cp, "Phase1BootTfSsnAsm", kind, mode, str(in_p), str(out_p)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ASM {kind}/{mode} failed:\n{res.stderr}\n{res.stdout}")
    status = res.stdout.strip()
    out_bytes = out_p.read_bytes() if (mode == "apply" and status == "PATCHED_OK") else None
    return status, out_bytes


def _rewrite_zip_bytes(raw_zip: bytes, replacements: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zin, zipfile.ZipFile(buf, "w") as zout:
        for info in zin.infolist():
            new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            new_info.compress_type = info.compress_type
            new_info.external_attr = info.external_attr
            new_info.comment = info.comment
            new_info.extra = info.extra
            new_info.create_system = info.create_system
            data = replacements[info.filename] if info.filename in replacements else zin.read(info.filename)
            zout.writestr(new_info, data)
    return buf.getvalue()


def _rewrite_jar_atomic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for info in zin.infolist():
            new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            # Strictly preserve ZIP_STORED on META-INF/jarjar/*.jar
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                new_info.compress_type = zipfile.ZIP_STORED
            else:
                new_info.compress_type = info.compress_type
            new_info.external_attr = info.external_attr
            new_info.comment = info.comment
            new_info.extra = info.extra
            new_info.create_system = info.create_system
            data = replacements[info.filename] if info.filename in replacements else zin.read(info.filename)
            zout.writestr(new_info, data)
    os.replace(tmp_jar, jar_path)


def main() -> int:
    ap = argparse.ArgumentParser(description="Patch TwilightForest ASMUtil/WallPillarBlock and StorageNetwork ShapeBuilder.")
    mode_grp = ap.add_mutually_exclusive_group(required=True)
    mode_grp.add_argument("--check", action="store_true")
    mode_grp.add_argument("--apply", action="store_true")
    ap.add_argument("--target", choices=("auto", "tf", "ssn"), default="auto")
    ap.add_argument("jar", type=Path)
    args = ap.parse_args()

    jar_path: Path = args.jar
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if args.target == "tf" or (args.target == "auto" and TF_JIJ_ENTRY in names and TF_WALL_PILLAR in names):
            mode_kind = "tf"
            if TF_JIJ_ENTRY not in names or TF_WALL_PILLAR not in names:
                print(f"ERROR: Missing TwilightForest targets in {jar_path}", file=sys.stderr)
                return 2
            jij_bytes = zf.read(TF_JIJ_ENTRY)
            wp_bytes = zf.read(TF_WALL_PILLAR)
            with zipfile.ZipFile(io.BytesIO(jij_bytes), "r") as inner:
                if TF_ASM_UTIL not in inner.namelist():
                    print(f"ERROR: Missing {TF_ASM_UTIL} in {TF_JIJ_ENTRY}", file=sys.stderr)
                    return 2
                asm_bytes = inner.read(TF_ASM_UTIL)
        elif args.target == "ssn" or (args.target == "auto" and SSN_SHAPE_BUILDER in names):
            mode_kind = "ssn"
            if SSN_SHAPE_BUILDER not in names:
                print(f"ERROR: Missing {SSN_SHAPE_BUILDER} in {jar_path}", file=sys.stderr)
                return 2
            sb_bytes = zf.read(SSN_SHAPE_BUILDER)
        else:
            print(f"ERROR: Missing target classes in {jar_path}", file=sys.stderr)
            return 2

    javac, java = _find_jdk()
    asm_cp = _find_asm_cp()

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        _compile_helper(tmp, javac, asm_cp)
        cp = f"{tmp}{os.pathsep}{asm_cp}"
        sub_mode = "check" if args.check else "apply"

        if mode_kind == "tf":
            st_asm, out_asm = _run_asm(java, cp, "tf_asm", sub_mode, asm_bytes, tmp)
            st_wp, out_wp = _run_asm(java, cp, "tf_wp", sub_mode, wp_bytes, tmp)
            if args.check:
                if st_asm == "PATCHED" and st_wp == "PATCHED":
                    print(f"OK (already patched, tf): {jar_path.name}")
                    return 0
                print(f"UNPATCHED (tf: asm={st_asm}, wp={st_wp}): {jar_path.name}")
                return 1
            repls: dict[str, bytes] = {}
            if out_asm is not None:
                repls[TF_JIJ_ENTRY] = _rewrite_zip_bytes(jij_bytes, {TF_ASM_UTIL: out_asm})
            if out_wp is not None:
                repls[TF_WALL_PILLAR] = out_wp
            if not repls:
                print(f"NOOP (already patched, tf): {jar_path.name}")
                return 0
            _rewrite_jar_atomic(jar_path, repls)
            print(f"PATCHED (tf): {jar_path.name} ({len(repls)} entries)")
            return 0

        st_sb, out_sb = _run_asm(java, cp, "ssn", sub_mode, sb_bytes, tmp)
        if args.check:
            if st_sb == "PATCHED":
                print(f"OK (already patched, ssn): {jar_path.name}")
                return 0
            print(f"UNPATCHED (ssn): {jar_path.name}")
            return 1
        if out_sb is None:
            print(f"NOOP (already patched, ssn): {jar_path.name}")
            return 0
        _rewrite_jar_atomic(jar_path, {SSN_SHAPE_BUILDER: out_sb})
        print(f"PATCHED (ssn): {jar_path.name} (1 class)")
        return 0


if __name__ == "__main__":
    sys.exit(main())
