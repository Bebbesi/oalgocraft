#!/usr/bin/env python3
"""p3q MC 26.4 patcher: fix Draconic Evolution Chaos Shard & 23 3D IItemRenderer items.

Root cause (board #691 #3):
  1. `Draconic-Evolution-26.4-3.1.4.9999.jar` ships full MC 26.4 `IItemRenderer`
     implementations (`RenderItemChaosShard`, `RenderItemDraconiumChest`,
     `RenderItemEnergyCrystal`, `RenderItemReactorComponent`, `RenderItemMobSoul`)
     that use `SubmitNodeCollector` + `CCRenderState.submit(...)`, but nothing wired
     them into MC 26.4's `ItemModel` pipeline. As a result, `p3f` fell back to
     `run3`'s `"layer0"` placeholder textures, causing:
       - `chaos_shard`, `large_chaos_frag`, `medium_chaos_frag`, `small_chaos_frag`
         to render as a flat dark grey 128x128 noise square (`item/chaos_crystal.png`),
       - `draconium_chest` to render as a flat draconium ingot,
       - all 9 energy crystals (`basic/wyvern/draconic_{io,relay,wireless}_crystal`)
         and all 8 reactor components (`reactor_core`, `reactor_stabilizer`,
         `reactor_injector`, `reactor_prt_*`) to render as generic core icons,
       - `mob_soul` to render as a flat dragon heart.
  2. Both `RenderItemChaosShard.<init>` (`models/item/chaos_shard.obj`) and
     `RenderTileChaosCrystal.<init>` (`models/block/chaos_crystal.obj`) call
     `new OBJParser(...).ignoreMtl().parse()` without `.quads()`, defaulting to
     `PrimitiveTopology.TRIANGLES` (3 verts/face) while submitting to MC 26.4
     `RenderTypes.entityTranslucent(...)` (`PrimitiveTopology.QUADS`, 4 verts/face),
     which scrambles triangle vertices across quads.

Fix (deterministic, idempotent, pure OW2 ASM — zero reflection on MC internals,
100% commutative with `patch_swarm_run3_assets_26_4.py` and `patch_swarm_p3f_invisible_items_26_4.py`):
  1. Patches `RenderItemChaosShard.<init>(Item)` and `RenderTileChaosCrystal.<init>(Context)`
     to invoke `OBJParser.quads()` immediately before `OBJParser.ignoreMtl()` so all
     triangle faces quadulate cleanly for `RenderTypes.entityTranslucent(...)`.
  2. Emits `com/brandon3055/draconicevolution/client/render/item/DECustomItemModels264`
     (+ `$BakingListener`, `$DEItemRendererModel`, `$RenderCall`, `$SpecialAdapter`,
     `$UnitExtentsSupplier`) and hooks `DEClient.init(IEventBus)` (client-only under
     `Dist.CLIENT`) to register a `ModelEvent.ModifyBakingResult` listener that wraps
     all 23 3D-rendered items (keeping all 22 modular tools/chestpieces on their crisp
     tier-colored 2D `item/tools/*.png` icons):
       - Lazy-instantiates each `IItemRenderer` on first render on the Render thread
         (safe after `ResourceManager` reload, falling back to `originalModel` on error).
       - Preserves the real `ItemDisplayContext`, applies `PerspectiveModel.getModelState()`
         centered around `(0.5, 0.5, 0.5)` (`T(+0.5) * M_perspective * T(-0.5)` so
         `LayerRenderState.applyTransform`'s `T(-0.5)` yields exact `M_perspective * T(-0.5)`),
         sets valid unit-cube extents, `usesBlockLight`, and `state.setAnimated()`.

Usage:
  python -B port/tools/patch_swarm_p3q_de_custom_items_26_4.py --check <mods_dir|jar>... [--asm-dir <dir>]
  python -B port/tools/patch_swarm_p3q_de_custom_items_26_4.py --apply <mods_dir|jar>... [--asm-dir <dir>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TARGET_JAR = "Draconic-Evolution-26.4-3.1.4.9999.jar"
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6

SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
DIGEST_RE = re.compile(r"^(?:SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:", re.IGNORECASE)

DE_CLIENT_CLS = "com/brandon3055/draconicevolution/init/DEClient.class"
CHAOS_SHARD_CLS = "com/brandon3055/draconicevolution/client/render/item/RenderItemChaosShard.class"
CHAOS_TILE_CLS = "com/brandon3055/draconicevolution/client/render/tile/RenderTileChaosCrystal.class"

HELPER_BASE = "com/brandon3055/draconicevolution/client/render/item/DECustomItemModels264"
HELPER_CLASSES = (
    f"{HELPER_BASE}.class",
    f"{HELPER_BASE}$BakingListener.class",
    f"{HELPER_BASE}$DEItemRendererModel.class",
    f"{HELPER_BASE}$RenderCall.class",
    f"{HELPER_BASE}$SpecialAdapter.class",
    f"{HELPER_BASE}$UnitExtentsSupplier.class",
)

MARKER_ENTRY = "META-INF/oalgo-p3q-de-custom-items-26.4.marker"
MARKER_VALUE = b"p3q-de-custom-items-26.4-v1\n"

ASM_PATCHER_JAVA = r"""
import java.io.IOException;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchP3qDeCustomItems implements Opcodes {
    private static final int CLASS_VERSION = V25;

    private static final String DE_CLIENT = "com/brandon3055/draconicevolution/init/DEClient";
    private static final String CHAOS_SHARD = "com/brandon3055/draconicevolution/client/render/item/RenderItemChaosShard";
    private static final String CHAOS_TILE = "com/brandon3055/draconicevolution/client/render/tile/RenderTileChaosCrystal";
    private static final String OBJ_PARSER = "codechicken/lib/render/model/OBJParser";
    private static final String OBJ_SELF_DESC = "()L" + OBJ_PARSER + ";";

    private static final String PKG = "com/brandon3055/draconicevolution/client/render/item/";
    private static final String HELPER = PKG + "DECustomItemModels264";
    private static final String BAKING_LISTENER = HELPER + "$BakingListener";
    private static final String MODEL_WRAPPER = HELPER + "$DEItemRendererModel";
    private static final String RENDER_CALL = HELPER + "$RenderCall";
    private static final String SPECIAL_ADAPTER = HELPER + "$SpecialAdapter";
    private static final String EXTENTS_SUPPLIER = HELPER + "$UnitExtentsSupplier";

    private static final String IEVENT_BUS = "net/neoforged/bus/api/IEventBus";
    private static final String MODIFY_BAKING = "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult";
    private static final String BAKING_RESULT = "net/minecraft/client/resources/model/ModelBakery$BakingResult";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String ITEM_MODEL = "net/minecraft/client/renderer/item/ItemModel";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM_RESOLVER = "net/minecraft/client/renderer/item/ItemModelResolver";
    private static final String DISPLAY_CTX = "net/minecraft/world/item/ItemDisplayContext";
    private static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    private static final String ITEM_OWNER = "net/minecraft/world/entity/ItemOwner";
    private static final String ISRS = "net/minecraft/client/renderer/item/ItemStackRenderState";
    private static final String LAYER = ISRS + "$LayerRenderState";
    private static final String SPECIAL_RENDERER = "net/minecraft/client/renderer/special/SpecialModelRenderer";
    private static final String POSE_STACK = "com/mojang/blaze3d/vertex/PoseStack";
    private static final String SUBMIT_COLLECTOR = "net/minecraft/client/renderer/SubmitNodeCollector";
    private static final String MINECRAFT = "net/minecraft/client/Minecraft";
    private static final String IITEM_RENDERER = "codechicken/lib/render/item/IItemRenderer";
    private static final String PERSPECTIVE_MODEL = "codechicken/lib/model/PerspectiveModel";
    private static final String PERSPECTIVE_STATE = "codechicken/lib/model/PerspectiveModelState";
    private static final String TRANSFORMATION = "com/mojang/math/Transformation";
    private static final String MATRIX4F = "org/joml/Matrix4f";
    private static final String MATRIX4FC = "org/joml/Matrix4fc";
    private static final String VECTOR3F = "org/joml/Vector3f";
    private static final String VECTOR3FC = "org/joml/Vector3fc";

    private static final String UPDATE_DESC =
        "(L" + ISRS + ";L" + ITEM_STACK + ";L" + ITEM_RESOLVER + ";L" + DISPLAY_CTX
        + ";L" + CLIENT_LEVEL + ";L" + ITEM_OWNER + ";I)V";

    private static final String REGISTER_DESC =
        "(Ljava/util/Map;Ljava/lang/String;Ljava/lang/String;ZZ)V";

    private static final Object[][] ITEMS_TO_REGISTER = {
        // Chaos shards & fragments (4)
        {"chaos_shard", "com.brandon3055.draconicevolution.client.render.item.RenderItemChaosShard$CHAOS_SHARD", true, false},
        {"large_chaos_frag", "com.brandon3055.draconicevolution.client.render.item.RenderItemChaosShard$CHAOS_FRAG_LARGE", true, false},
        {"medium_chaos_frag", "com.brandon3055.draconicevolution.client.render.item.RenderItemChaosShard$CHAOS_FRAG_MEDIUM", true, false},
        {"small_chaos_frag", "com.brandon3055.draconicevolution.client.render.item.RenderItemChaosShard$CHAOS_FRAG_SMALL", true, false},
        // Draconium chest (1)
        {"draconium_chest", "com.brandon3055.draconicevolution.client.render.item.RenderItemDraconiumChest", true, false},
        // Energy crystals (9)
        {"basic_io_crystal", "com.brandon3055.draconicevolution.client.render.item.RenderItemEnergyCrystal$ITEM_BASIC_IO_CRYSTAL", true, false},
        {"basic_relay_crystal", "com.brandon3055.draconicevolution.client.render.item.RenderItemEnergyCrystal$ITEM_BASIC_RELAY_CRYSTAL", true, false},
        {"basic_wireless_crystal", "com.brandon3055.draconicevolution.client.render.item.RenderItemEnergyCrystal$ITEM_BASIC_WIRELESS_CRYSTAL", true, false},
        {"wyvern_io_crystal", "com.brandon3055.draconicevolution.client.render.item.RenderItemEnergyCrystal$ITEM_WYVERN_IO_CRYSTAL", true, false},
        {"wyvern_relay_crystal", "com.brandon3055.draconicevolution.client.render.item.RenderItemEnergyCrystal$ITEM_WYVERN_RELAY_CRYSTAL", true, false},
        {"wyvern_wireless_crystal", "com.brandon3055.draconicevolution.client.render.item.RenderItemEnergyCrystal$ITEM_WYVERN_WIRELESS_CRYSTAL", true, false},
        {"draconic_io_crystal", "com.brandon3055.draconicevolution.client.render.item.RenderItemEnergyCrystal$ITEM_DRACONIC_IO_CRYSTAL", true, false},
        {"draconic_relay_crystal", "com.brandon3055.draconicevolution.client.render.item.RenderItemEnergyCrystal$ITEM_DRACONIC_RELAY_CRYSTAL", true, false},
        {"draconic_wireless_crystal", "com.brandon3055.draconicevolution.client.render.item.RenderItemEnergyCrystal$ITEM_DRACONIC_WIRELESS_CRYSTAL", true, false},
        // Reactor components (8)
        {"reactor_core", "com.brandon3055.draconicevolution.client.render.item.RenderItemReactorComponent", true, false},
        {"reactor_stabilizer", "com.brandon3055.draconicevolution.client.render.item.RenderItemReactorComponent", true, false},
        {"reactor_injector", "com.brandon3055.draconicevolution.client.render.item.RenderItemReactorComponent", true, false},
        {"reactor_prt_focus_ring", "com.brandon3055.draconicevolution.client.render.item.RenderItemReactorComponent", true, false},
        {"reactor_prt_in_rotor", "com.brandon3055.draconicevolution.client.render.item.RenderItemReactorComponent", true, false},
        {"reactor_prt_out_rotor", "com.brandon3055.draconicevolution.client.render.item.RenderItemReactorComponent", true, false},
        {"reactor_prt_rotor_full", "com.brandon3055.draconicevolution.client.render.item.RenderItemReactorComponent", true, false},
        {"reactor_prt_stab_frame", "com.brandon3055.draconicevolution.client.render.item.RenderItemReactorComponent", true, false},
        // Mob soul (1; requires active ClientLevel to instantiate preview entity safely)
        {"mob_soul", "com.brandon3055.draconicevolution.client.render.item.RenderItemMobSoul", false, true},
    };

    private static final class SafeClassWriter extends ClassWriter {
        SafeClassWriter(int flags) {
            super(flags);
        }

        SafeClassWriter(ClassReader cr, int flags) {
            super(cr, flags);
        }

        @Override
        protected String getCommonSuperClass(String type1, String type2) {
            if (type1.equals(type2)) {
                return type1;
            }
            return "java/lang/Object";
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            throw new IllegalArgumentException("Usage: PatchP3qDeCustomItems <mode:check|apply> <workDir>");
        }
        String mode = args[0];
        Path workDir = Path.of(args[1]);
        Path deClientPath = workDir.resolve(DE_CLIENT + ".class");
        Path shardPath = workDir.resolve(CHAOS_SHARD + ".class");
        Path tilePath = workDir.resolve(CHAOS_TILE + ".class");

        byte[] deClientBytes = Files.readAllBytes(deClientPath);
        byte[] shardBytes = Files.readAllBytes(shardPath);
        byte[] tileBytes = Files.readAllBytes(tilePath);

        boolean clientPatched = isDeClientPatched(deClientBytes);
        boolean shardPatched = isObjQuadsPatched(shardBytes);
        boolean tilePatched = isObjQuadsPatched(tileBytes);

        if ("check".equals(mode)) {
            System.out.println("CHECK client=" + clientPatched + " shard_quads=" + shardPatched + " tile_quads=" + tilePatched);
            System.exit((clientPatched && shardPatched && tilePatched) ? 0 : 1);
            return;
        }
        if (!"apply".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        byte[] newDeClient = clientPatched ? deClientBytes : patchDeClient(deClientBytes);
        byte[] newShard = shardPatched ? shardBytes : patchObjQuads(shardBytes, "RenderItemChaosShard");
        byte[] newTile = tilePatched ? tileBytes : patchObjQuads(tileBytes, "RenderTileChaosCrystal");

        byte[] helperMain = buildHelperMain();
        byte[] bakingListener = buildBakingListener();
        byte[] modelWrapper = buildModelWrapper();
        byte[] renderCall = buildRenderCall();
        byte[] specialAdapter = buildSpecialAdapter();
        byte[] extentsSupplier = buildUnitExtentsSupplier();

        verifyClass("DEClient", newDeClient);
        verifyClass("RenderItemChaosShard", newShard);
        verifyClass("RenderTileChaosCrystal", newTile);
        verifyClass("DECustomItemModels264", helperMain);
        verifyClass("DECustomItemModels264$BakingListener", bakingListener);
        verifyClass("DECustomItemModels264$DEItemRendererModel", modelWrapper);
        verifyClass("DECustomItemModels264$RenderCall", renderCall);
        verifyClass("DECustomItemModels264$SpecialAdapter", specialAdapter);
        verifyClass("DECustomItemModels264$UnitExtentsSupplier", extentsSupplier);

        writeBytes(deClientPath, newDeClient);
        writeBytes(shardPath, newShard);
        writeBytes(tilePath, newTile);
        writeBytes(workDir.resolve(HELPER + ".class"), helperMain);
        writeBytes(workDir.resolve(BAKING_LISTENER + ".class"), bakingListener);
        writeBytes(workDir.resolve(MODEL_WRAPPER + ".class"), modelWrapper);
        writeBytes(workDir.resolve(RENDER_CALL + ".class"), renderCall);
        writeBytes(workDir.resolve(SPECIAL_ADAPTER + ".class"), specialAdapter);
        writeBytes(workDir.resolve(EXTENTS_SUPPLIER + ".class"), extentsSupplier);

        System.out.println(
            "APPLIED client_changed=" + (!clientPatched)
            + " shard_changed=" + (!shardPatched)
            + " tile_changed=" + (!tilePatched)
            + " verified=9/9"
        );
    }

    private static void writeBytes(Path path, byte[] data) throws IOException {
        Files.createDirectories(path.getParent());
        Files.write(path, data);
    }

    private static void verifyClass(String label, byte[] bytecode) throws Exception {
        ClassReader cr = new ClassReader(bytecode);
        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(cr, false, new PrintWriter(sw));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException(
                    "BasicVerifier failed for " + label + "." + mn.name + mn.desc + ": " + e.getMessage(),
                    e
                );
            }
        }
    }

    private static boolean isDeClientPatched(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);
        String initDesc = "(L" + IEVENT_BUS + ";)V";
        for (MethodNode mn : cn.methods) {
            if ("init".equals(mn.name) && initDesc.equals(mn.desc)) {
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode min
                            && HELPER.equals(min.owner)
                            && "init".equals(min.name)
                            && initDesc.equals(min.desc)) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    private static boolean isObjQuadsPatched(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if (!"<init>".equals(mn.name)) {
                continue;
            }
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode min
                        && OBJ_PARSER.equals(min.owner)
                        && "quads".equals(min.name)
                        && OBJ_SELF_DESC.equals(min.desc)) {
                    return true;
                }
            }
        }
        return false;
    }

    private static byte[] patchDeClient(byte[] bytecode) {
        ClassReader cr = new ClassReader(bytecode);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        String initDesc = "(L" + IEVENT_BUS + ";)V";
        boolean patched = false;
        for (MethodNode mn : cn.methods) {
            if (!"init".equals(mn.name) || !initDesc.equals(mn.desc)) {
                continue;
            }
            AbstractInsnNode lastRet = null;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn.getOpcode() == RETURN) {
                    lastRet = insn;
                }
            }
            if (lastRet == null) {
                throw new IllegalStateException("DEClient.init: RETURN not found");
            }
            InsnList add = new InsnList();
            add.add(new VarInsnNode(ALOAD, 0));
            add.add(new MethodInsnNode(INVOKESTATIC, HELPER, "init", initDesc, false));
            mn.instructions.insertBefore(lastRet, add);
            patched = true;
            break;
        }
        if (!patched) {
            throw new IllegalStateException("DEClient.init(IEventBus) not found");
        }
        SafeClassWriter cw = new SafeClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchObjQuads(byte[] bytecode, String label) {
        ClassReader cr = new ClassReader(bytecode);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        int hits = 0;
        for (MethodNode mn : cn.methods) {
            if (!"<init>".equals(mn.name)) {
                continue;
            }
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn instanceof MethodInsnNode min
                        && OBJ_PARSER.equals(min.owner)
                        && "ignoreMtl".equals(min.name)
                        && OBJ_SELF_DESC.equals(min.desc)) {
                    mn.instructions.insertBefore(
                        min,
                        new MethodInsnNode(INVOKEVIRTUAL, OBJ_PARSER, "quads", OBJ_SELF_DESC, false)
                    );
                    hits++;
                }
            }
        }
        if (hits == 0) {
            throw new IllegalStateException(label + ".<init>: OBJParser.ignoreMtl() call not found");
        }
        SafeClassWriter cw = new SafeClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] buildHelperMain() {
        SafeClassWriter cw = new SafeClassWriter(ClassWriter.COMPUTE_MAXS | ClassWriter.COMPUTE_FRAMES);
        cw.visit(CLASS_VERSION, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, HELPER, null, "java/lang/Object", null);
        cw.visitSource("DECustomItemModels264.java", null);
        cw.visitInnerClass(BAKING_LISTENER, HELPER, "BakingListener", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(MODEL_WRAPPER, HELPER, "DEItemRendererModel", ACC_PUBLIC | ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(RENDER_CALL, HELPER, "RenderCall", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(SPECIAL_ADAPTER, HELPER, "SpecialAdapter", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(EXTENTS_SUPPLIER, HELPER, "UnitExtentsSupplier", ACC_STATIC | ACC_FINAL);

        // static final Vector3fc[] UNIT_EXTENTS
        cw.visitField(ACC_STATIC | ACC_FINAL, "UNIT_EXTENTS", "[L" + VECTOR3FC + ";", null, null).visitEnd();
        // static final Supplier UNIT_EXTENTS_SUPPLIER
        cw.visitField(ACC_STATIC | ACC_FINAL, "UNIT_EXTENTS_SUPPLIER", "Ljava/util/function/Supplier;", null, null).visitEnd();

        // <clinit>
        MethodVisitor clinit = cw.visitMethod(ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.visitCode();
        clinit.visitIntInsn(BIPUSH, 8);
        clinit.visitTypeInsn(ANEWARRAY, VECTOR3FC);
        float[][] corners = {
            {0f, 0f, 0f}, {1f, 0f, 0f}, {0f, 1f, 0f}, {1f, 1f, 0f},
            {0f, 0f, 1f}, {1f, 0f, 1f}, {0f, 1f, 1f}, {1f, 1f, 1f}
        };
        for (int i = 0; i < corners.length; i++) {
            clinit.visitInsn(DUP);
            clinit.visitIntInsn(BIPUSH, i);
            clinit.visitTypeInsn(NEW, VECTOR3F);
            clinit.visitInsn(DUP);
            clinit.visitInsn(corners[i][0] == 0f ? FCONST_0 : FCONST_1);
            clinit.visitInsn(corners[i][1] == 0f ? FCONST_0 : FCONST_1);
            clinit.visitInsn(corners[i][2] == 0f ? FCONST_0 : FCONST_1);
            clinit.visitMethodInsn(INVOKESPECIAL, VECTOR3F, "<init>", "(FFF)V", false);
            clinit.visitInsn(AASTORE);
        }
        clinit.visitFieldInsn(PUTSTATIC, HELPER, "UNIT_EXTENTS", "[L" + VECTOR3FC + ";");

        clinit.visitTypeInsn(NEW, EXTENTS_SUPPLIER);
        clinit.visitInsn(DUP);
        clinit.visitMethodInsn(INVOKESPECIAL, EXTENTS_SUPPLIER, "<init>", "()V", false);
        clinit.visitFieldInsn(PUTSTATIC, HELPER, "UNIT_EXTENTS_SUPPLIER", "Ljava/util/function/Supplier;");
        clinit.visitInsn(RETURN);
        clinit.visitMaxs(0, 0);
        clinit.visitEnd();

        // private <init>()
        MethodVisitor ctor = cw.visitMethod(ACC_PRIVATE, "<init>", "()V", null, null);
        ctor.visitCode();
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        ctor.visitInsn(RETURN);
        ctor.visitMaxs(0, 0);
        ctor.visitEnd();

        // public static void init(IEventBus modEventBus)
        MethodVisitor init = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "init", "(L" + IEVENT_BUS + ";)V", null, null);
        init.visitCode();
        Label doneInit = new Label();
        init.visitVarInsn(ALOAD, 0);
        init.visitJumpInsn(IFNULL, doneInit);
        init.visitVarInsn(ALOAD, 0);
        init.visitLdcInsn(Type.getObjectType(MODIFY_BAKING));
        init.visitTypeInsn(NEW, BAKING_LISTENER);
        init.visitInsn(DUP);
        init.visitMethodInsn(INVOKESPECIAL, BAKING_LISTENER, "<init>", "()V", false);
        init.visitMethodInsn(
            INVOKEINTERFACE,
            IEVENT_BUS,
            "addListener",
            "(Ljava/lang/Class;Ljava/util/function/Consumer;)V",
            true
        );
        init.visitLabel(doneInit);
        init.visitInsn(RETURN);
        init.visitMaxs(0, 0);
        init.visitEnd();

        // public static void onModifyBakingResult(ModelEvent$ModifyBakingResult event)
        MethodVisitor ombr = cw.visitMethod(
            ACC_PUBLIC | ACC_STATIC, "onModifyBakingResult", "(L" + MODIFY_BAKING + ";)V", null, null
        );
        ombr.visitCode();
        Label retOmbr = new Label();
        ombr.visitVarInsn(ALOAD, 0);
        ombr.visitJumpInsn(IFNULL, retOmbr);
        ombr.visitVarInsn(ALOAD, 0);
        ombr.visitMethodInsn(INVOKEVIRTUAL, MODIFY_BAKING, "getBakingResult", "()L" + BAKING_RESULT + ";", false);
        ombr.visitMethodInsn(INVOKEVIRTUAL, BAKING_RESULT, "itemStackModels", "()Ljava/util/Map;", false);
        ombr.visitVarInsn(ASTORE, 1);
        ombr.visitVarInsn(ALOAD, 1);
        ombr.visitJumpInsn(IFNULL, retOmbr);

        for (Object[] entry : ITEMS_TO_REGISTER) {
            ombr.visitVarInsn(ALOAD, 1);
            ombr.visitLdcInsn(entry[0]);
            ombr.visitLdcInsn(entry[1]);
            ombr.visitInsn(((Boolean) entry[2]) ? ICONST_1 : ICONST_0);
            ombr.visitInsn(((Boolean) entry[3]) ? ICONST_1 : ICONST_0);
            ombr.visitMethodInsn(INVOKESTATIC, HELPER, "register", REGISTER_DESC, false);
        }

        ombr.visitLabel(retOmbr);
        ombr.visitInsn(RETURN);
        ombr.visitMaxs(0, 0);
        ombr.visitEnd();

        // private static void register(Map models, String path, String className, boolean usesBlockLight, boolean requireLevel)
        MethodVisitor reg = cw.visitMethod(ACC_PRIVATE | ACC_STATIC, "register", REGISTER_DESC, null, null);
        reg.visitCode();
        reg.visitLdcInsn("draconicevolution");
        reg.visitVarInsn(ALOAD, 1);
        reg.visitMethodInsn(
            INVOKESTATIC,
            IDENTIFIER,
            "fromNamespaceAndPath",
            "(Ljava/lang/String;Ljava/lang/String;)L" + IDENTIFIER + ";",
            false
        );
        reg.visitVarInsn(ASTORE, 5);

        reg.visitVarInsn(ALOAD, 0);
        reg.visitVarInsn(ALOAD, 5);
        reg.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true);
        reg.visitTypeInsn(CHECKCAST, ITEM_MODEL);
        reg.visitVarInsn(ASTORE, 6);

        reg.visitVarInsn(ALOAD, 0);
        reg.visitVarInsn(ALOAD, 5);
        reg.visitTypeInsn(NEW, MODEL_WRAPPER);
        reg.visitInsn(DUP);
        reg.visitVarInsn(ALOAD, 2);
        reg.visitVarInsn(ALOAD, 6);
        reg.visitVarInsn(ILOAD, 3);
        reg.visitVarInsn(ILOAD, 4);
        reg.visitMethodInsn(
            INVOKESPECIAL,
            MODEL_WRAPPER,
            "<init>",
            "(Ljava/lang/String;L" + ITEM_MODEL + ";ZZ)V",
            false
        );
        reg.visitMethodInsn(
            INVOKEINTERFACE,
            "java/util/Map",
            "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;",
            true
        );
        reg.visitInsn(POP);
        reg.visitInsn(RETURN);
        reg.visitMaxs(0, 0);
        reg.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    private static byte[] buildBakingListener() {
        SafeClassWriter cw = new SafeClassWriter(ClassWriter.COMPUTE_MAXS | ClassWriter.COMPUTE_FRAMES);
        cw.visit(
            CLASS_VERSION,
            ACC_FINAL | ACC_SUPER,
            BAKING_LISTENER,
            null,
            "java/lang/Object",
            new String[] { "java/util/function/Consumer" }
        );
        cw.visitSource("DECustomItemModels264.java", null);
        cw.visitInnerClass(BAKING_LISTENER, HELPER, "BakingListener", ACC_STATIC | ACC_FINAL);

        MethodVisitor ctor = cw.visitMethod(0, "<init>", "()V", null, null);
        ctor.visitCode();
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        ctor.visitInsn(RETURN);
        ctor.visitMaxs(0, 0);
        ctor.visitEnd();

        MethodVisitor acc = cw.visitMethod(ACC_PUBLIC, "accept", "(Ljava/lang/Object;)V", null, null);
        acc.visitCode();
        acc.visitVarInsn(ALOAD, 1);
        acc.visitTypeInsn(CHECKCAST, MODIFY_BAKING);
        acc.visitMethodInsn(INVOKESTATIC, HELPER, "onModifyBakingResult", "(L" + MODIFY_BAKING + ";)V", false);
        acc.visitInsn(RETURN);
        acc.visitMaxs(0, 0);
        acc.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    private static byte[] buildModelWrapper() {
        SafeClassWriter cw = new SafeClassWriter(ClassWriter.COMPUTE_MAXS | ClassWriter.COMPUTE_FRAMES);
        cw.visit(
            CLASS_VERSION,
            ACC_PUBLIC | ACC_FINAL | ACC_SUPER,
            MODEL_WRAPPER,
            null,
            "java/lang/Object",
            new String[] { ITEM_MODEL }
        );
        cw.visitSource("DECustomItemModels264.java", null);
        cw.visitInnerClass(MODEL_WRAPPER, HELPER, "DEItemRendererModel", ACC_PUBLIC | ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(RENDER_CALL, HELPER, "RenderCall", ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(SPECIAL_ADAPTER, HELPER, "SpecialAdapter", ACC_STATIC | ACC_FINAL);

        cw.visitField(ACC_PRIVATE | ACC_FINAL, "rendererClassName", "Ljava/lang/String;", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "fallbackModel", "L" + ITEM_MODEL + ";", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "usesBlockLight", "Z", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "requireLevel", "Z", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "adapter", "L" + SPECIAL_ADAPTER + ";", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_VOLATILE, "cachedRenderer", "L" + IITEM_RENDERER + ";", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_VOLATILE, "initFailed", "Z", null, null).visitEnd();

        // public <init>(String rendererClassName, ItemModel fallbackModel, boolean usesBlockLight, boolean requireLevel)
        MethodVisitor ctor = cw.visitMethod(
            ACC_PUBLIC, "<init>", "(Ljava/lang/String;L" + ITEM_MODEL + ";ZZ)V", null, null
        );
        ctor.visitCode();
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitVarInsn(ALOAD, 1);
        ctor.visitFieldInsn(PUTFIELD, MODEL_WRAPPER, "rendererClassName", "Ljava/lang/String;");
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitVarInsn(ALOAD, 2);
        ctor.visitFieldInsn(PUTFIELD, MODEL_WRAPPER, "fallbackModel", "L" + ITEM_MODEL + ";");
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitVarInsn(ILOAD, 3);
        ctor.visitFieldInsn(PUTFIELD, MODEL_WRAPPER, "usesBlockLight", "Z");
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitVarInsn(ILOAD, 4);
        ctor.visitFieldInsn(PUTFIELD, MODEL_WRAPPER, "requireLevel", "Z");
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitTypeInsn(NEW, SPECIAL_ADAPTER);
        ctor.visitInsn(DUP);
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitMethodInsn(INVOKESPECIAL, SPECIAL_ADAPTER, "<init>", "(L" + MODEL_WRAPPER + ";)V", false);
        ctor.visitFieldInsn(PUTFIELD, MODEL_WRAPPER, "adapter", "L" + SPECIAL_ADAPTER + ";");
        ctor.visitInsn(RETURN);
        ctor.visitMaxs(0, 0);
        ctor.visitEnd();

        // Direct test constructor: public <init>(IItemRenderer prebuilt, ItemModel fallbackModel, boolean usesBlockLight, boolean requireLevel)
        MethodVisitor ctorDirect = cw.visitMethod(
            ACC_PUBLIC, "<init>", "(L" + IITEM_RENDERER + ";L" + ITEM_MODEL + ";ZZ)V", null, null
        );
        ctorDirect.visitCode();
        ctorDirect.visitVarInsn(ALOAD, 0);
        ctorDirect.visitInsn(ACONST_NULL);
        ctorDirect.visitVarInsn(ALOAD, 2);
        ctorDirect.visitVarInsn(ILOAD, 3);
        ctorDirect.visitVarInsn(ILOAD, 4);
        ctorDirect.visitMethodInsn(
            INVOKESPECIAL, MODEL_WRAPPER, "<init>", "(Ljava/lang/String;L" + ITEM_MODEL + ";ZZ)V", false
        );
        ctorDirect.visitVarInsn(ALOAD, 0);
        ctorDirect.visitVarInsn(ALOAD, 1);
        ctorDirect.visitFieldInsn(PUTFIELD, MODEL_WRAPPER, "cachedRenderer", "L" + IITEM_RENDERER + ";");
        ctorDirect.visitInsn(RETURN);
        ctorDirect.visitMaxs(0, 0);
        ctorDirect.visitEnd();

        // synchronized IItemRenderer getOrCreateRenderer()
        MethodVisitor gocr = cw.visitMethod(ACC_SYNCHRONIZED, "getOrCreateRenderer", "()L" + IITEM_RENDERER + ";", null, null);
        gocr.visitCode();
        Label tryStart = new Label();
        Label tryEnd = new Label();
        Label catchHandler = new Label();
        gocr.visitTryCatchBlock(tryStart, tryEnd, catchHandler, "java/lang/Throwable");

        gocr.visitVarInsn(ALOAD, 0);
        gocr.visitFieldInsn(GETFIELD, MODEL_WRAPPER, "cachedRenderer", "L" + IITEM_RENDERER + ";");
        gocr.visitVarInsn(ASTORE, 1);
        Label notCached = new Label();
        gocr.visitVarInsn(ALOAD, 1);
        gocr.visitJumpInsn(IFNULL, notCached);
        gocr.visitVarInsn(ALOAD, 1);
        gocr.visitInsn(ARETURN);

        gocr.visitLabel(notCached);
        Label notFailed = new Label();
        gocr.visitVarInsn(ALOAD, 0);
        gocr.visitFieldInsn(GETFIELD, MODEL_WRAPPER, "initFailed", "Z");
        gocr.visitJumpInsn(IFEQ, notFailed);
        gocr.visitInsn(ACONST_NULL);
        gocr.visitInsn(ARETURN);

        gocr.visitLabel(notFailed);
        Label hasName = new Label();
        gocr.visitVarInsn(ALOAD, 0);
        gocr.visitFieldInsn(GETFIELD, MODEL_WRAPPER, "rendererClassName", "Ljava/lang/String;");
        gocr.visitJumpInsn(IFNONNULL, hasName);
        gocr.visitVarInsn(ALOAD, 0);
        gocr.visitInsn(ICONST_1);
        gocr.visitFieldInsn(PUTFIELD, MODEL_WRAPPER, "initFailed", "Z");
        gocr.visitInsn(ACONST_NULL);
        gocr.visitInsn(ARETURN);

        gocr.visitLabel(hasName);
        gocr.visitLabel(tryStart);
        gocr.visitVarInsn(ALOAD, 0);
        gocr.visitFieldInsn(GETFIELD, MODEL_WRAPPER, "rendererClassName", "Ljava/lang/String;");
        gocr.visitMethodInsn(INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false);
        gocr.visitInsn(ICONST_0);
        gocr.visitTypeInsn(ANEWARRAY, "java/lang/Class");
        gocr.visitMethodInsn(
            INVOKEVIRTUAL, "java/lang/Class", "getDeclaredConstructor", "([Ljava/lang/Class;)Ljava/lang/reflect/Constructor;", false
        );
        gocr.visitInsn(ICONST_0);
        gocr.visitTypeInsn(ANEWARRAY, "java/lang/Object");
        gocr.visitMethodInsn(
            INVOKEVIRTUAL, "java/lang/reflect/Constructor", "newInstance", "([Ljava/lang/Object;)Ljava/lang/Object;", false
        );
        gocr.visitTypeInsn(CHECKCAST, IITEM_RENDERER);
        gocr.visitVarInsn(ASTORE, 2);
        gocr.visitVarInsn(ALOAD, 0);
        gocr.visitVarInsn(ALOAD, 2);
        gocr.visitFieldInsn(PUTFIELD, MODEL_WRAPPER, "cachedRenderer", "L" + IITEM_RENDERER + ";");
        gocr.visitLabel(tryEnd);
        gocr.visitVarInsn(ALOAD, 2);
        gocr.visitInsn(ARETURN);

        gocr.visitLabel(catchHandler);
        gocr.visitVarInsn(ASTORE, 2);
        gocr.visitVarInsn(ALOAD, 0);
        gocr.visitInsn(ICONST_1);
        gocr.visitFieldInsn(PUTFIELD, MODEL_WRAPPER, "initFailed", "Z");
        gocr.visitInsn(ACONST_NULL);
        gocr.visitInsn(ARETURN);
        gocr.visitMaxs(0, 0);
        gocr.visitEnd();

        // public void update(state, stack, resolver, displayContext, level, owner, seed)
        // locals: 0=this, 1=state, 2=stack, 3=resolver, 4=ctx, 5=level, 6=owner, 7=seed
        //         8=renderer, 9=layer, 10=mat, 11=pms, 12=tf
        MethodVisitor upd = cw.visitMethod(ACC_PUBLIC, "update", UPDATE_DESC, null, null);
        upd.visitCode();

        Label fallbackLabel = new Label();
        Label levelOk = new Label();

        // If requireLevel && level == null && (mc == null || mc.level == null) -> fallback
        upd.visitVarInsn(ALOAD, 0);
        upd.visitFieldInsn(GETFIELD, MODEL_WRAPPER, "requireLevel", "Z");
        upd.visitJumpInsn(IFEQ, levelOk);
        upd.visitVarInsn(ALOAD, 5);
        upd.visitJumpInsn(IFNONNULL, levelOk);
        upd.visitMethodInsn(INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false);
        upd.visitVarInsn(ASTORE, 8);
        upd.visitVarInsn(ALOAD, 8);
        upd.visitJumpInsn(IFNULL, fallbackLabel);
        upd.visitVarInsn(ALOAD, 8);
        upd.visitFieldInsn(GETFIELD, MINECRAFT, "level", "L" + CLIENT_LEVEL + ";");
        upd.visitJumpInsn(IFNULL, fallbackLabel);

        upd.visitLabel(levelOk);
        upd.visitVarInsn(ALOAD, 0);
        upd.visitMethodInsn(INVOKEVIRTUAL, MODEL_WRAPPER, "getOrCreateRenderer", "()L" + IITEM_RENDERER + ";", false);
        upd.visitVarInsn(ASTORE, 8);
        upd.visitVarInsn(ALOAD, 8);
        upd.visitJumpInsn(IFNULL, fallbackLabel);

        // state.appendModelIdentityElement(this);
        upd.visitVarInsn(ALOAD, 1);
        upd.visitVarInsn(ALOAD, 0);
        upd.visitMethodInsn(INVOKEVIRTUAL, ISRS, "appendModelIdentityElement", "(Ljava/lang/Object;)V", false);

        // state.setAnimated();
        upd.visitVarInsn(ALOAD, 1);
        upd.visitMethodInsn(INVOKEVIRTUAL, ISRS, "setAnimated", "()V", false);

        // LayerRenderState layer = state.newLayer();
        upd.visitVarInsn(ALOAD, 1);
        upd.visitMethodInsn(INVOKEVIRTUAL, ISRS, "newLayer", "()L" + LAYER + ";", false);
        upd.visitVarInsn(ASTORE, 9);

        // layer.setUsesBlockLight(this.usesBlockLight);
        upd.visitVarInsn(ALOAD, 9);
        upd.visitVarInsn(ALOAD, 0);
        upd.visitFieldInsn(GETFIELD, MODEL_WRAPPER, "usesBlockLight", "Z");
        upd.visitMethodInsn(INVOKEVIRTUAL, LAYER, "setUsesBlockLight", "(Z)V", false);

        // layer.setExtents(DECustomItemModels264.UNIT_EXTENTS_SUPPLIER);
        upd.visitVarInsn(ALOAD, 9);
        upd.visitFieldInsn(GETSTATIC, HELPER, "UNIT_EXTENTS_SUPPLIER", "Ljava/util/function/Supplier;");
        upd.visitMethodInsn(INVOKEVIRTUAL, LAYER, "setExtents", "(Ljava/util/function/Supplier;)V", false);

        // Matrix4f mat = new Matrix4f().translate(0.5f, 0.5f, 0.5f);
        upd.visitTypeInsn(NEW, MATRIX4F);
        upd.visitInsn(DUP);
        upd.visitMethodInsn(INVOKESPECIAL, MATRIX4F, "<init>", "()V", false);
        upd.visitLdcInsn(0.5f);
        upd.visitLdcInsn(0.5f);
        upd.visitLdcInsn(0.5f);
        upd.visitMethodInsn(INVOKEVIRTUAL, MATRIX4F, "translate", "(FFF)L" + MATRIX4F + ";", false);
        upd.visitVarInsn(ASTORE, 10);

        // PerspectiveModelState pms = renderer.getModelState();
        upd.visitVarInsn(ALOAD, 8);
        upd.visitMethodInsn(INVOKEINTERFACE, PERSPECTIVE_MODEL, "getModelState", "()L" + PERSPECTIVE_STATE + ";", true);
        upd.visitVarInsn(ASTORE, 11);

        Label skipTf = new Label();
        upd.visitVarInsn(ALOAD, 11);
        upd.visitJumpInsn(IFNULL, skipTf);
        upd.visitVarInsn(ALOAD, 11);
        upd.visitVarInsn(ALOAD, 4);
        upd.visitMethodInsn(
            INVOKEVIRTUAL, PERSPECTIVE_STATE, "getTransform", "(L" + DISPLAY_CTX + ";)L" + TRANSFORMATION + ";", false
        );
        upd.visitVarInsn(ASTORE, 12);
        upd.visitVarInsn(ALOAD, 12);
        upd.visitJumpInsn(IFNULL, skipTf);
        upd.visitVarInsn(ALOAD, 12);
        upd.visitFieldInsn(GETSTATIC, TRANSFORMATION, "IDENTITY", "L" + TRANSFORMATION + ";");
        upd.visitJumpInsn(IF_ACMPEQ, skipTf);
        upd.visitVarInsn(ALOAD, 10);
        upd.visitVarInsn(ALOAD, 12);
        upd.visitMethodInsn(INVOKEVIRTUAL, TRANSFORMATION, "getMatrix", "()L" + MATRIX4FC + ";", false);
        upd.visitMethodInsn(INVOKEVIRTUAL, MATRIX4F, "mul", "(L" + MATRIX4FC + ";)L" + MATRIX4F + ";", false);
        upd.visitInsn(POP);

        upd.visitLabel(skipTf);
        // mat.translate(-0.5f, -0.5f, -0.5f);
        upd.visitVarInsn(ALOAD, 10);
        upd.visitLdcInsn(-0.5f);
        upd.visitLdcInsn(-0.5f);
        upd.visitLdcInsn(-0.5f);
        upd.visitMethodInsn(INVOKEVIRTUAL, MATRIX4F, "translate", "(FFF)L" + MATRIX4F + ";", false);
        upd.visitInsn(POP);

        // layer.setLocalTransform(mat);
        upd.visitVarInsn(ALOAD, 9);
        upd.visitVarInsn(ALOAD, 10);
        upd.visitMethodInsn(INVOKEVIRTUAL, LAYER, "setLocalTransform", "(L" + MATRIX4FC + ";)V", false);

        // layer.setupSpecialModel(this.adapter, new RenderCall(stack.copy(), displayContext));
        upd.visitVarInsn(ALOAD, 9);
        upd.visitVarInsn(ALOAD, 0);
        upd.visitFieldInsn(GETFIELD, MODEL_WRAPPER, "adapter", "L" + SPECIAL_ADAPTER + ";");
        upd.visitTypeInsn(NEW, RENDER_CALL);
        upd.visitInsn(DUP);
        upd.visitVarInsn(ALOAD, 2);
        upd.visitMethodInsn(INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false);
        upd.visitVarInsn(ALOAD, 4);
        upd.visitMethodInsn(
            INVOKESPECIAL, RENDER_CALL, "<init>", "(L" + ITEM_STACK + ";L" + DISPLAY_CTX + ";)V", false
        );
        upd.visitMethodInsn(
            INVOKEVIRTUAL, LAYER, "setupSpecialModel", "(L" + SPECIAL_RENDERER + ";Ljava/lang/Object;)V", false
        );
        upd.visitInsn(RETURN);

        // Fallback path
        upd.visitLabel(fallbackLabel);
        Label doneFallback = new Label();
        upd.visitVarInsn(ALOAD, 0);
        upd.visitFieldInsn(GETFIELD, MODEL_WRAPPER, "fallbackModel", "L" + ITEM_MODEL + ";");
        upd.visitJumpInsn(IFNULL, doneFallback);
        upd.visitVarInsn(ALOAD, 0);
        upd.visitFieldInsn(GETFIELD, MODEL_WRAPPER, "fallbackModel", "L" + ITEM_MODEL + ";");
        upd.visitVarInsn(ALOAD, 1);
        upd.visitVarInsn(ALOAD, 2);
        upd.visitVarInsn(ALOAD, 3);
        upd.visitVarInsn(ALOAD, 4);
        upd.visitVarInsn(ALOAD, 5);
        upd.visitVarInsn(ALOAD, 6);
        upd.visitVarInsn(ILOAD, 7);
        upd.visitMethodInsn(INVOKEINTERFACE, ITEM_MODEL, "update", UPDATE_DESC, true);
        upd.visitLabel(doneFallback);
        upd.visitInsn(RETURN);
        upd.visitMaxs(0, 0);
        upd.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    private static byte[] buildRenderCall() {
        SafeClassWriter cw = new SafeClassWriter(ClassWriter.COMPUTE_MAXS | ClassWriter.COMPUTE_FRAMES);
        cw.visit(CLASS_VERSION, ACC_FINAL | ACC_SUPER, RENDER_CALL, null, "java/lang/Object", null);
        cw.visitSource("DECustomItemModels264.java", null);
        cw.visitInnerClass(RENDER_CALL, HELPER, "RenderCall", ACC_STATIC | ACC_FINAL);

        cw.visitField(ACC_FINAL, "stack", "L" + ITEM_STACK + ";", null, null).visitEnd();
        cw.visitField(ACC_FINAL, "displayContext", "L" + DISPLAY_CTX + ";", null, null).visitEnd();

        MethodVisitor ctor = cw.visitMethod(0, "<init>", "(L" + ITEM_STACK + ";L" + DISPLAY_CTX + ";)V", null, null);
        ctor.visitCode();
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitVarInsn(ALOAD, 1);
        ctor.visitFieldInsn(PUTFIELD, RENDER_CALL, "stack", "L" + ITEM_STACK + ";");
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitVarInsn(ALOAD, 2);
        ctor.visitFieldInsn(PUTFIELD, RENDER_CALL, "displayContext", "L" + DISPLAY_CTX + ";");
        ctor.visitInsn(RETURN);
        ctor.visitMaxs(0, 0);
        ctor.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    private static byte[] buildSpecialAdapter() {
        SafeClassWriter cw = new SafeClassWriter(ClassWriter.COMPUTE_MAXS | ClassWriter.COMPUTE_FRAMES);
        cw.visit(
            CLASS_VERSION,
            ACC_FINAL | ACC_SUPER,
            SPECIAL_ADAPTER,
            null,
            "java/lang/Object",
            new String[] { SPECIAL_RENDERER }
        );
        cw.visitSource("DECustomItemModels264.java", null);
        cw.visitInnerClass(SPECIAL_ADAPTER, HELPER, "SpecialAdapter", ACC_STATIC | ACC_FINAL);

        cw.visitField(ACC_PRIVATE | ACC_FINAL, "owner", "L" + MODEL_WRAPPER + ";", null, null).visitEnd();

        MethodVisitor ctor = cw.visitMethod(0, "<init>", "(L" + MODEL_WRAPPER + ";)V", null, null);
        ctor.visitCode();
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitVarInsn(ALOAD, 1);
        ctor.visitFieldInsn(PUTFIELD, SPECIAL_ADAPTER, "owner", "L" + MODEL_WRAPPER + ";");
        ctor.visitInsn(RETURN);
        ctor.visitMaxs(0, 0);
        ctor.visitEnd();

        // public void submit(Object arg, PoseStack ps, SubmitNodeCollector collector, int light, int overlay, boolean hasFoil, int outlineColor)
        String submitDesc = "(Ljava/lang/Object;L" + POSE_STACK + ";L" + SUBMIT_COLLECTOR + ";IIZI)V";
        MethodVisitor sub = cw.visitMethod(ACC_PUBLIC, "submit", submitDesc, null, null);
        sub.visitCode();
        Label tryStart = new Label();
        Label tryEnd = new Label();
        Label catchBlock = new Label();
        Label retLabel = new Label();
        sub.visitTryCatchBlock(tryStart, tryEnd, catchBlock, "java/lang/Throwable");

        sub.visitVarInsn(ALOAD, 1);
        sub.visitTypeInsn(INSTANCEOF, RENDER_CALL);
        sub.visitJumpInsn(IFEQ, retLabel);
        sub.visitVarInsn(ALOAD, 1);
        sub.visitTypeInsn(CHECKCAST, RENDER_CALL);
        sub.visitVarInsn(ASTORE, 8);

        sub.visitVarInsn(ALOAD, 0);
        sub.visitFieldInsn(GETFIELD, SPECIAL_ADAPTER, "owner", "L" + MODEL_WRAPPER + ";");
        sub.visitMethodInsn(INVOKEVIRTUAL, MODEL_WRAPPER, "getOrCreateRenderer", "()L" + IITEM_RENDERER + ";", false);
        sub.visitVarInsn(ASTORE, 9);
        sub.visitVarInsn(ALOAD, 9);
        sub.visitJumpInsn(IFNULL, retLabel);

        sub.visitLabel(tryStart);
        sub.visitVarInsn(ALOAD, 9);
        sub.visitVarInsn(ALOAD, 8);
        sub.visitFieldInsn(GETFIELD, RENDER_CALL, "stack", "L" + ITEM_STACK + ";");
        sub.visitVarInsn(ALOAD, 8);
        sub.visitFieldInsn(GETFIELD, RENDER_CALL, "displayContext", "L" + DISPLAY_CTX + ";");
        sub.visitVarInsn(ALOAD, 2);
        sub.visitVarInsn(ALOAD, 3);
        sub.visitVarInsn(ILOAD, 4);
        sub.visitVarInsn(ILOAD, 5);
        sub.visitMethodInsn(
            INVOKEINTERFACE,
            IITEM_RENDERER,
            "renderItem",
            "(L" + ITEM_STACK + ";L" + DISPLAY_CTX + ";L" + POSE_STACK + ";L" + SUBMIT_COLLECTOR + ";II)V",
            true
        );
        sub.visitLabel(tryEnd);
        sub.visitJumpInsn(GOTO, retLabel);

        sub.visitLabel(catchBlock);
        sub.visitInsn(POP);

        sub.visitLabel(retLabel);
        sub.visitInsn(RETURN);
        sub.visitMaxs(0, 0);
        sub.visitEnd();

        // public void getExtents(Consumer<Vector3fc> out)
        MethodVisitor ge = cw.visitMethod(ACC_PUBLIC, "getExtents", "(Ljava/util/function/Consumer;)V", null, null);
        ge.visitCode();
        ge.visitFieldInsn(GETSTATIC, HELPER, "UNIT_EXTENTS", "[L" + VECTOR3FC + ";");
        ge.visitVarInsn(ASTORE, 2);
        ge.visitInsn(ICONST_0);
        ge.visitVarInsn(ISTORE, 3);
        Label loopHead = new Label();
        Label loopEnd = new Label();
        ge.visitLabel(loopHead);
        ge.visitVarInsn(ILOAD, 3);
        ge.visitVarInsn(ALOAD, 2);
        ge.visitInsn(ARRAYLENGTH);
        ge.visitJumpInsn(IF_ICMPGE, loopEnd);
        ge.visitVarInsn(ALOAD, 1);
        ge.visitVarInsn(ALOAD, 2);
        ge.visitVarInsn(ILOAD, 3);
        ge.visitInsn(AALOAD);
        ge.visitMethodInsn(INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true);
        ge.visitIincInsn(3, 1);
        ge.visitJumpInsn(GOTO, loopHead);
        ge.visitLabel(loopEnd);
        ge.visitInsn(RETURN);
        ge.visitMaxs(0, 0);
        ge.visitEnd();

        // public Object extractArgument(ItemStack stack) { return null; }
        MethodVisitor ea = cw.visitMethod(ACC_PUBLIC, "extractArgument", "(L" + ITEM_STACK + ";)Ljava/lang/Object;", null, null);
        ea.visitCode();
        ea.visitInsn(ACONST_NULL);
        ea.visitInsn(ARETURN);
        ea.visitMaxs(0, 0);
        ea.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    private static byte[] buildUnitExtentsSupplier() {
        SafeClassWriter cw = new SafeClassWriter(ClassWriter.COMPUTE_MAXS | ClassWriter.COMPUTE_FRAMES);
        cw.visit(
            CLASS_VERSION,
            ACC_FINAL | ACC_SUPER,
            EXTENTS_SUPPLIER,
            null,
            "java/lang/Object",
            new String[] { "java/util/function/Supplier" }
        );
        cw.visitSource("DECustomItemModels264.java", null);
        cw.visitInnerClass(EXTENTS_SUPPLIER, HELPER, "UnitExtentsSupplier", ACC_STATIC | ACC_FINAL);

        MethodVisitor ctor = cw.visitMethod(0, "<init>", "()V", null, null);
        ctor.visitCode();
        ctor.visitVarInsn(ALOAD, 0);
        ctor.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        ctor.visitInsn(RETURN);
        ctor.visitMaxs(0, 0);
        ctor.visitEnd();

        MethodVisitor get = cw.visitMethod(ACC_PUBLIC, "get", "()Ljava/lang/Object;", null, null);
        get.visitCode();
        get.visitFieldInsn(GETSTATIC, HELPER, "UNIT_EXTENTS", "[L" + VECTOR3FC + ";");
        get.visitInsn(ARETURN);
        get.visitMaxs(0, 0);
        get.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }
}
"""


def find_javac() -> str:
    env_java_home = os.environ.get("JAVA_HOME")
    exe = "javac.exe" if os.name == "nt" else "javac"
    if env_java_home:
        cand = Path(env_java_home) / "bin" / exe
        if cand.is_file():
            return str(cand)
    found = shutil.which("javac")
    if found:
        return found
    if os.name == "nt":
        for root_str in (
            r"C:\Program Files\Eclipse Adoptium",
            r"C:\Program Files\Java",
            r"C:\Program Files\Microsoft",
        ):
            root = Path(root_str)
            if root.is_dir():
                for p in sorted(root.glob("jdk-25*/bin/javac.exe"), reverse=True):
                    if p.is_file():
                        return str(p)
                for p in sorted(root.glob("jdk-*/bin/javac.exe"), reverse=True):
                    if p.is_file():
                        return str(p)
    raise FileNotFoundError("JDK javac not found (set JAVA_HOME or put javac on PATH)")


def find_java_from_javac(javac: str) -> str:
    exe = "java.exe" if os.name == "nt" else "java"
    cand = Path(javac).parent / exe
    if cand.is_file():
        return str(cand)
    found = shutil.which("java")
    if found:
        return found
    raise FileNotFoundError("JDK java not found")


def find_asm_classpath(extra_asm_dirs: list[Path] | None = None) -> list[str]:
    cand_dirs: list[Path] = []
    if extra_asm_dirs:
        cand_dirs.extend(extra_asm_dirs)
    env_asm = os.environ.get("ASM_DIR")
    if env_asm:
        cand_dirs.append(Path(env_asm))
    repo_root = Path(__file__).resolve().parents[2]
    cand_dirs.append(repo_root / "_client" / "libraries" / "org" / "ow2" / "asm")
    cand_dirs.append(Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm")
    cand_dirs.append(Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")

    for d in cand_dirs:
        if not d.is_dir():
            continue
        by_artifact: dict[str, Path] = {}
        for j in sorted(d.rglob("asm*.jar")):
            name = j.name
            if not j.is_file() or "sources" in name or "javadoc" in name or "commons" in name:
                continue
            m = re.match(r"^(asm(?:-(?:tree|util|analysis))?)-(\d+(?:\.\d+)*)\.jar$", name)
            if not m:
                continue
            art = m.group(1)
            ver = tuple(int(x) for x in m.group(2).split("."))
            prev = by_artifact.get(art)
            if prev is None:
                by_artifact[art] = j.resolve()
            else:
                pm = re.match(r"^(asm(?:-(?:tree|util|analysis))?)-(\d+(?:\.\d+)*)\.jar$", prev.name)
                pver = tuple(int(x) for x in pm.group(2).split(".")) if pm else (0,)
                if ver > pver:
                    by_artifact[art] = j.resolve()
        required = ("asm", "asm-tree", "asm-util", "asm-analysis")
        if all(k in by_artifact for k in required):
            return [str(by_artifact[k]) for k in required]
    raise FileNotFoundError(
        "OW2 ASM 9.x jars (asm, asm-tree, asm-util, asm-analysis) not found "
        "(pass --asm-dir or set ASM_DIR)"
    )


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    unfolded: list[str] = []
    for line in text.split("\n"):
        if line.startswith(" ") and unfolded:
            unfolded[-1] += line[1:]
        else:
            unfolded.append(line)

    out_lines: list[str] = []
    for line in unfolded:
        if line == "":
            break
        if DIGEST_RE.match(line):
            continue
        out_lines.append(line)

    if not out_lines:
        return b"Manifest-Version: 1.0\r\n\r\n"
    return ("\r\n".join(out_lines) + "\r\n\r\n").encode("utf-8")


def run_asm_tool(
    jar_path: Path,
    mode: str,
    asm_dirs: list[Path] | None = None,
) -> tuple[int, dict[str, bytes], str]:
    javac = find_javac()
    java = find_java_from_javac(javac)
    asm_jars = find_asm_classpath(asm_dirs)
    sep = ";" if os.name == "nt" else ":"
    asm_cp = sep.join(asm_jars)

    with tempfile.TemporaryDirectory(prefix="oalgo_p3q_de_items_") as td:
        tdir = Path(td)
        tool_dir = tdir / "tool"
        work_dir = tdir / "work"
        tool_dir.mkdir()
        work_dir.mkdir()

        java_src = tool_dir / "PatchP3qDeCustomItems.java"
        java_src.write_text(ASM_PATCHER_JAVA, encoding="utf-8", newline="\n")

        compile_af = tdir / "compile_cp.txt"
        compile_af.write_text(
            '-cp "' + asm_cp.replace("\\", "\\\\") + '"\n',
            encoding="utf-8",
            newline="\n",
        )
        rc_c = subprocess.run(
            [javac, f"@{compile_af}", "-d", str(tool_dir), str(java_src)],
            capture_output=True,
            text=True,
        )
        if rc_c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{rc_c.stdout}\n{rc_c.stderr}")

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in (DE_CLIENT_CLS, CHAOS_SHARD_CLS, CHAOS_TILE_CLS):
                if rel not in names:
                    raise RuntimeError(f"Missing expected class {rel} in {jar_path.name}")
                dst = work_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))

        run_af = tdir / "run_cp.txt"
        run_af.write_text(
            '-cp "' + (str(tool_dir) + sep + asm_cp).replace("\\", "\\\\") + '"\n',
            encoding="utf-8",
            newline="\n",
        )
        rc_r = subprocess.run(
            [java, f"@{run_af}", "PatchP3qDeCustomItems", mode, str(work_dir)],
            capture_output=True,
            text=True,
        )
        if mode == "check":
            return rc_r.returncode, {}, (rc_r.stdout + rc_r.stderr).strip()
        if rc_r.returncode != 0:
            raise RuntimeError(f"ASM patcher failed:\n{rc_r.stdout}\n{rc_r.stderr}")

        out_entries: dict[str, bytes] = {}
        for rel in (*HELPER_CLASSES, DE_CLIENT_CLS, CHAOS_SHARD_CLS, CHAOS_TILE_CLS):
            p = work_dir / rel
            if not p.is_file():
                raise RuntimeError(f"ASM patcher did not emit {rel}")
            out_entries[rel] = p.read_bytes()
        out_entries[MARKER_ENTRY] = MARKER_VALUE
        return 0, out_entries, (rc_r.stdout + rc_r.stderr).strip()


def is_jar_patched(jar_path: Path, asm_dirs: list[Path] | None = None) -> tuple[bool, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if MARKER_ENTRY not in names or zf.read(MARKER_ENTRY) != MARKER_VALUE:
            return False, "marker missing/outdated"
        for rel in HELPER_CLASSES:
            if rel not in names:
                return False, f"missing helper {rel}"
    rc, _, msg = run_asm_tool(jar_path, "check", asm_dirs)
    return rc == 0, msg


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".oalgo_p3q_tmp_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            for info in zin.infolist():
                name = info.filename
                if SIG_RE.match(name):
                    continue
                if name in updates:
                    zi = zipfile.ZipInfo(filename=name, date_time=ENTRY_TIME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, updates[name])
                    written.add(name)
                    continue
                data = zin.read(name)
                if name == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(data)
                zi = zipfile.ZipInfo(filename=name, date_time=info.date_time)
                zi.external_attr = info.external_attr
                if info.is_dir() or name.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, data)
                written.add(name)

            for name in sorted(updates):
                if name in written:
                    continue
                zi = zipfile.ZipInfo(filename=name, date_time=ENTRY_TIME)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, updates[name])
                written.add(name)

        with zipfile.ZipFile(tmp_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")

        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def collect_target_jars(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            cand = p / TARGET_JAR
            if cand.is_file():
                r = cand.resolve()
                if r not in seen:
                    seen.add(r)
                    found.append(cand)
        elif p.is_file() and p.name == TARGET_JAR:
            r = p.resolve()
            if r not in seen:
                seen.add(r)
                found.append(p)
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="p3q Draconic Evolution MC 26.4 Chaos Shard & 3D IItemRenderer patcher"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether Draconic-Evolution jar is patched")
    mode.add_argument("--apply", action="store_true", help="Apply patch idempotently to Draconic-Evolution jar")
    parser.add_argument("--asm-dir", action="append", default=[], help="Directory containing OW2 ASM 9.x jars")
    parser.add_argument("paths", nargs="+", help="Mods directory or Draconic-Evolution-26.4-3.1.4.9999.jar path(s)")
    args = parser.parse_args(argv)

    asm_dirs = [Path(d) for d in args.asm_dir]
    jars = collect_target_jars(args.paths)
    if not jars:
        print(f"[p3q-de-custom-items] ERROR: no {TARGET_JAR} found in {args.paths}", file=sys.stderr)
        return 2

    pending = 0
    for jar in jars:
        patched, detail = is_jar_patched(jar, asm_dirs)
        if args.check:
            status = "OK" if patched else "PENDING"
            print(f"[p3q-de-custom-items] CHECK {status}: {jar.name} ({detail})")
            if not patched:
                pending += 1
        else:
            if patched:
                print(f"[p3q-de-custom-items] UP-TO-DATE: {jar.name} ({detail})")
                continue
            _, updates, msg = run_asm_tool(jar, "apply", asm_dirs)
            rewrite_jar(jar, updates)
            ok, check_msg = is_jar_patched(jar, asm_dirs)
            if not ok:
                print(f"[p3q-de-custom-items] ERROR: post-apply check failed for {jar.name}: {check_msg}", file=sys.stderr)
                return 2
            print(f"[p3q-de-custom-items] APPLIED: {jar.name} ({msg}; {check_msg})")

    return 1 if (args.check and pending > 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
