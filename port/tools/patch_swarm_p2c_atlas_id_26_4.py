#!/usr/bin/env python3
"""Swarm Phase 2c (#329) AtlasManager.getAtlasOrThrow definition-ID ASM patcher for MC 26.4.

In MC 26.4, AtlasManager.getAtlasOrThrow(Identifier) queries `atlasById` (keyed by
AtlasConfig.definitionLocation, e.g. `minecraft:blocks`), NOT `atlasByTexture`
(`minecraft:textures/atlas/blocks.png`), throwing IllegalArgumentException on miss.

Deterministic, idempotent --apply / --check patcher using OW2 ASM 9.x
(EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames) fixing all 13 confirmed
texture-path call sites across 10 outer jars (11 v69 classes, incl. 2 STORED JiJs):

  1. goety-3.2.3.jar (2 sites)
     - com/Polarice3/Goety/client/render/block/MandalaRenderer::render:
       TextureAtlas.LOCATION_BLOCKS -> AtlasIds.BLOCKS
     - com/Vivideru/Goety/client/render/model/VaultVariantModel::atlasSprite:
       TextureAtlas.LOCATION_BLOCKS -> AtlasIds.BLOCKS
  2. catnip-neoforge-1.0.99999+mc26.4.jar (1 site)
     - net/createmod/catnip/api/client/platform/ClientFluidHelper::getStillTextureOrMissing:
       TextureAtlas.LOCATION_BLOCKS -> AtlasIds.BLOCKS
  3. create-26.4-6.0.11.jar (1 site, nested STORED JiJ)
     - META-INF/jarjar/catnip-neoforge-1.0.99999+mc26.4.jar ::
       net/createmod/catnip/api/client/platform/ClientFluidHelper::getStillTextureOrMissing:
       TextureAtlas.LOCATION_BLOCKS -> AtlasIds.BLOCKS (preserves STORED + size + CRC32)
  4. AE2-Suite-26.4.jar (1 site)
     - appeng/client/render/effects/CraftingParticle$ItemParticle::getSprite:
       SingleQuadParticle$Layer.OPAQUE_TERRAIN.textureAtlasLocation() -> AtlasIds.BLOCKS
  5. Re-Avaritia-neoforge-26.4-1.4.4-release.jar (1 site)
     - committee/nova/mods/avaritia/api/client/util/TextureUtils::getTextureMap:
       TextureAtlas.LOCATION_BLOCKS -> AtlasIds.BLOCKS
  6. Immersive-Vehicles-26.4-24.0.0.jar (1 site)
     - mcinterface261/InterfaceRender::getDefaultBlockTexture:
       GETSTATIC BLOCK_TEXTURE_LOCATION -> AtlasIds.BLOCKS (call site only; field untouched)
  7. CodeChickenLib-26.4-4.6.1.1.jar (2 sites)
     - codechicken/lib/gui/modular/sprite/Material::lambda$fromSprite$0 & $1:
       wrap atlasLocation with private static synthetic oalgo$atlasIdFromTexture(Identifier)
       stripping `textures/atlas/` prefix and `.png` suffix while preserving Material.atlasLocation
  8. kubejs-neoforge-26.4-8.0.6.jar (2 sites)
     - dev/latvian/mods/kubejs/core/MinecraftClientKJS::lambda$kjs$getBlockTextureAtlas$0:
       TextureAtlas.LOCATION_BLOCKS -> AtlasIds.BLOCKS
     - dev/latvian/mods/kubejs/core/MinecraftClientKJS::lambda$kjs$getParticleTextureAtlas$0:
       TextureAtlas.LOCATION_PARTICLES -> AtlasIds.PARTICLES
  9. ars_nouveau-26.4-5.14.0.jar (1 site, nested STORED JiJ)
     - META-INF/jarjar/nuggets-neoforge-26.4-1.1.1.jar ::
       com/hollingsworth/nuggets/client/rendering/RenderFluidBlock::renderFluidBlock:
       TextureAtlas.LOCATION_BLOCKS -> AtlasIds.BLOCKS (preserves STORED + size + CRC32)
 10. journeymap-neoforge-26.4-6.0.12.jar (1 site)
     - journeymap/client/mod/impl/Bibliocraft::getSprites:
       TextureAtlas.LOCATION_BLOCKS -> AtlasIds.BLOCKS

Usage:
  python port/tools/patch_swarm_p2c_atlas_id_26_4.py --check [mods_dir] [--asm-dir <dir>]
  python port/tools/patch_swarm_p2c_atlas_id_26_4.py --apply [mods_dir] [--asm-dir <dir>]
"""

from __future__ import annotations

import argparse
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

CLIENT_DIR = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client"
DEFAULT_MODS_DIR = Path(os.environ.get("OALGO_MODS_DIR", str(CLIENT_DIR / "game" / "mods")))
DEFAULT_ASM_DIR = Path(os.environ.get("OALGO_ASM_DIR", str(CLIENT_DIR / "libraries" / "org" / "ow2" / "asm")))

GOETY_JAR = "goety-3.2.3.jar"
CATNIP_JAR = "catnip-neoforge-1.0.99999+mc26.4.jar"
CREATE_JAR = "create-26.4-6.0.11.jar"
AE2_JAR = "AE2-Suite-26.4.jar"
AVARITIA_JAR = "Re-Avaritia-neoforge-26.4-1.4.4-release.jar"
IV_JAR = "Immersive-Vehicles-26.4-24.0.0.jar"
CCL_JAR = "CodeChickenLib-26.4-4.6.1.1.jar"
KUBEJS_JAR = "kubejs-neoforge-26.4-8.0.6.jar"
ARS_JAR = "ars_nouveau-26.4-5.14.0.jar"
JM_JAR = "journeymap-neoforge-26.4-6.0.12.jar"

CATNIP_JIJ = "META-INF/jarjar/catnip-neoforge-1.0.99999+mc26.4.jar"
NUGGETS_JIJ = "META-INF/jarjar/nuggets-neoforge-26.4-1.1.1.jar"

# (key, outer_jar, nested_jij_or_None, class_entry)
TARGETS: tuple[tuple[str, str, str | None, str], ...] = (
    ("goety_mandala", GOETY_JAR, None, "com/Polarice3/Goety/client/render/block/MandalaRenderer.class"),
    ("goety_vault", GOETY_JAR, None, "com/Vivideru/Goety/client/render/model/VaultVariantModel.class"),
    ("catnip_outer", CATNIP_JAR, None, "net/createmod/catnip/api/client/platform/ClientFluidHelper.class"),
    ("catnip_jij", CREATE_JAR, CATNIP_JIJ, "net/createmod/catnip/api/client/platform/ClientFluidHelper.class"),
    ("ae2_particle", AE2_JAR, None, "appeng/client/render/effects/CraftingParticle$ItemParticle.class"),
    ("avaritia_tex", AVARITIA_JAR, None, "committee/nova/mods/avaritia/api/client/util/TextureUtils.class"),
    ("iv_render", IV_JAR, None, "mcinterface261/InterfaceRender.class"),
    ("ccl_material", CCL_JAR, None, "codechicken/lib/gui/modular/sprite/Material.class"),
    ("kubejs_client", KUBEJS_JAR, None, "dev/latvian/mods/kubejs/core/MinecraftClientKJS.class"),
    ("nuggets_jij", ARS_JAR, NUGGETS_JIJ, "com/hollingsworth/nuggets/client/rendering/RenderFluidBlock.class"),
    ("journeymap_biblio", JM_JAR, None, "journeymap/client/mod/impl/Bibliocraft.class"),
)
OWNED_JARS = frozenset(jar for _, jar, _, _ in TARGETS)

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_ASM_SRC = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class SwarmP2cAtlasIdAsmPatcher {
    private static final String ID_OWNER = "net/minecraft/resources/Identifier";
    private static final String ID_DESC = "L" + ID_OWNER + ";";
    private static final String STR_OWNER = "java/lang/String";
    private static final String ATLAS_MGR = "net/minecraft/client/resources/model/sprite/AtlasManager";
    private static final String GET_ATLAS_DESC = "(" + ID_DESC + ")Lnet/minecraft/client/renderer/texture/TextureAtlas;";
    private static final String TEX_ATLAS = "net/minecraft/client/renderer/texture/TextureAtlas";
    private static final String ATLAS_IDS = "net/minecraft/data/AtlasIds";
    private static final String PARTICLE_LAYER = "net/minecraft/client/particle/SingleQuadParticle$Layer";
    private static final String CCL_MAT = "codechicken/lib/gui/modular/sprite/Material";
    private static final String CCL_HELPER = "oalgo$atlasIdFromTexture";
    private static final String CCL_HELPER_DESC = "(" + ID_DESC + ")" + ID_DESC;

    public static void main(String[] args) throws IOException {
        if (args.length < 3 || (args.length - 1) % 2 != 0) {
            System.err.println("Usage: SwarmP2cAtlasIdAsmPatcher (--check|--apply) (<key> <classFile>)...");
            System.exit(2);
        }
        boolean apply;
        if ("--apply".equals(args[0])) {
            apply = true;
        } else if ("--check".equals(args[0])) {
            apply = false;
        } else {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
            return;
        }

        for (int i = 1; i < args.length; i += 2) {
            String key = args[i];
            Path clsPath = Path.of(args[i + 1]);
            byte[] orig = Files.readAllBytes(clsPath);
            ClassReader cr = new ClassReader(orig);
            ClassNode cn = new ClassNode();
            cr.accept(cn, ClassReader.EXPAND_FRAMES);

            int changed;
            try {
                changed = dispatch(key, cn);
            } catch (RuntimeException ex) {
                System.err.println("ERROR|" + key + "|" + ex.getMessage());
                System.exit(2);
                return;
            }

            if (changed == 0) {
                System.out.println("OK|" + key);
            } else if (!apply) {
                System.out.println("PENDING|" + key + "|" + changed);
            } else {
                ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Files.write(clsPath, cw.toByteArray());
                System.out.println("PATCHED|" + key + "|" + changed);
            }
        }
    }

    private static int dispatch(String key, ClassNode cn) {
        switch (key) {
            case "goety_mandala":
                expectClass(cn, "com/Polarice3/Goety/client/render/block/MandalaRenderer");
                return swapGetStatic(
                        findMethod(cn, "render",
                                "(Lcom/Polarice3/Goety/common/blocks/entities/MandalaBlockEntity;"
                                        + "FLcom/mojang/blaze3d/vertex/PoseStack;"
                                        + "Lcom/Polarice3/Goety/client/render/GoetyBufferSource;II)V"),
                        TEX_ATLAS, "LOCATION_BLOCKS", "BLOCKS", 1);
            case "goety_vault":
                expectClass(cn, "com/Vivideru/Goety/client/render/model/VaultVariantModel");
                return swapGetStatic(
                        findMethod(cn, "atlasSprite",
                                "(" + ID_DESC + ")Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;"),
                        TEX_ATLAS, "LOCATION_BLOCKS", "BLOCKS", 1);
            case "catnip_outer":
            case "catnip_jij":
                expectClass(cn, "net/createmod/catnip/api/client/platform/ClientFluidHelper");
                return swapGetStatic(
                        findMethod(cn, "getStillTextureOrMissing",
                                "(Lnet/minecraft/core/TypedInstance;)Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;"),
                        TEX_ATLAS, "LOCATION_BLOCKS", "BLOCKS", 1);
            case "ae2_particle":
                expectClass(cn, "appeng/client/render/effects/CraftingParticle$ItemParticle");
                return patchAe2Particle(cn);
            case "avaritia_tex":
                expectClass(cn, "committee/nova/mods/avaritia/api/client/util/TextureUtils");
                return swapGetStatic(
                        findMethod(cn, "getTextureMap", "()Lnet/minecraft/client/renderer/texture/TextureAtlas;"),
                        TEX_ATLAS, "LOCATION_BLOCKS", "BLOCKS", 1);
            case "iv_render":
                expectClass(cn, "mcinterface261/InterfaceRender");
                return swapGetStatic(
                        findMethod(cn, "getDefaultBlockTexture", "(Ljava/lang/String;)[F"),
                        "mcinterface261/InterfaceRender", "BLOCK_TEXTURE_LOCATION", "BLOCKS", 1);
            case "ccl_material":
                expectClass(cn, CCL_MAT);
                return patchCclMaterial(cn);
            case "kubejs_client":
                expectClass(cn, "dev/latvian/mods/kubejs/core/MinecraftClientKJS");
                int a = swapGetStatic(
                        findMethod(cn, "lambda$kjs$getBlockTextureAtlas$0",
                                "(" + ID_DESC + ")Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;"),
                        TEX_ATLAS, "LOCATION_BLOCKS", "BLOCKS", 1);
                int b = swapGetStatic(
                        findMethod(cn, "lambda$kjs$getParticleTextureAtlas$0",
                                "(" + ID_DESC + ")Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;"),
                        TEX_ATLAS, "LOCATION_PARTICLES", "PARTICLES", 1);
                return a + b;
            case "nuggets_jij":
                expectClass(cn, "com/hollingsworth/nuggets/client/rendering/RenderFluidBlock");
                return swapGetStatic(
                        findMethod(cn, "renderFluidBlock",
                                "(Lnet/minecraft/world/level/block/state/BlockState;"
                                        + "Lnet/minecraft/world/level/Level;"
                                        + "Lnet/minecraft/core/BlockPos;"
                                        + "Lcom/mojang/blaze3d/vertex/PoseStack;"
                                        + "Lcom/mojang/blaze3d/vertex/VertexConsumer;Z)V"),
                        TEX_ATLAS, "LOCATION_BLOCKS", "BLOCKS", 1);
            case "journeymap_biblio":
                expectClass(cn, "journeymap/client/mod/impl/Bibliocraft");
                return swapGetStatic(
                        findMethod(cn, "getSprites",
                                "(Ljourneymap/client/model/block/BlockMD;"
                                        + "Ljourneymap/client/model/chunk/ChunkMD;"
                                        + "Lnet/minecraft/core/BlockPos;)Ljava/util/Collection;"),
                        TEX_ATLAS, "LOCATION_BLOCKS", "BLOCKS", 1);
            default:
                throw new IllegalArgumentException("Unknown patch key: " + key);
        }
    }

    private static void expectClass(ClassNode cn, String expected) {
        if (!expected.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class " + cn.name + " (expected " + expected + ")");
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n.getPrevious();
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static boolean isGetAtlasOrThrow(AbstractInsnNode n) {
        if (!(n instanceof MethodInsnNode)) {
            return false;
        }
        MethodInsnNode mi = (MethodInsnNode) n;
        return mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && ATLAS_MGR.equals(mi.owner)
                && "getAtlasOrThrow".equals(mi.name)
                && GET_ATLAS_DESC.equals(mi.desc);
    }

    private static int swapGetStatic(
            MethodNode mn, String oldOwner, String oldField, String newAtlasField, int expected) {
        int oldCount = 0;
        int newCount = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!isGetAtlasOrThrow(n)) {
                continue;
            }
            AbstractInsnNode prev = prevReal(n);
            if (prev instanceof FieldInsnNode && prev.getOpcode() == Opcodes.GETSTATIC) {
                FieldInsnNode fi = (FieldInsnNode) prev;
                if (oldOwner.equals(fi.owner) && oldField.equals(fi.name) && ID_DESC.equals(fi.desc)) {
                    fi.owner = ATLAS_IDS;
                    fi.name = newAtlasField;
                    oldCount++;
                } else if (ATLAS_IDS.equals(fi.owner) && newAtlasField.equals(fi.name) && ID_DESC.equals(fi.desc)) {
                    newCount++;
                }
            }
        }
        if (oldCount == 0 && newCount == expected) {
            return 0;
        }
        if (oldCount == expected && newCount == 0) {
            return oldCount;
        }
        throw new IllegalStateException(mn.name + ": unexpected getAtlasOrThrow match count (old="
                + oldCount + ", new=" + newCount + ", expected=" + expected + ")");
    }

    private static int patchAe2Particle(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getSprite",
                "(Lnet/minecraft/client/multiplayer/ClientLevel;"
                        + "Lnet/minecraft/world/item/ItemStack;"
                        + "Lnet/minecraft/util/RandomSource;)"
                        + "Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;");
        int oldCount = 0;
        int newCount = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (!isGetAtlasOrThrow(n)) {
                continue;
            }
            AbstractInsnNode p1 = prevReal(n);
            if (p1 instanceof MethodInsnNode
                    && p1.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && PARTICLE_LAYER.equals(((MethodInsnNode) p1).owner)
                    && "textureAtlasLocation".equals(((MethodInsnNode) p1).name)
                    && ("()" + ID_DESC).equals(((MethodInsnNode) p1).desc)) {
                AbstractInsnNode p2 = prevReal(p1);
                if (p2 instanceof FieldInsnNode
                        && p2.getOpcode() == Opcodes.GETSTATIC
                        && PARTICLE_LAYER.equals(((FieldInsnNode) p2).owner)
                        && "OPAQUE_TERRAIN".equals(((FieldInsnNode) p2).name)
                        && ("L" + PARTICLE_LAYER + ";").equals(((FieldInsnNode) p2).desc)) {
                    mn.instructions.set(p2, new FieldInsnNode(Opcodes.GETSTATIC, ATLAS_IDS, "BLOCKS", ID_DESC));
                    mn.instructions.remove(p1);
                    oldCount++;
                }
            } else if (p1 instanceof FieldInsnNode
                    && p1.getOpcode() == Opcodes.GETSTATIC
                    && ATLAS_IDS.equals(((FieldInsnNode) p1).owner)
                    && "BLOCKS".equals(((FieldInsnNode) p1).name)
                    && ID_DESC.equals(((FieldInsnNode) p1).desc)) {
                newCount++;
            }
        }
        if (oldCount == 0 && newCount == 1) {
            return 0;
        }
        if (oldCount == 1 && newCount == 0) {
            return 1;
        }
        throw new IllegalStateException("AE2 getSprite: unexpected site count (old=" + oldCount + ", new=" + newCount + ")");
    }

    private static int patchCclMaterial(ClassNode cn) {
        boolean hasHelper = false;
        for (MethodNode mn : cn.methods) {
            if (CCL_HELPER.equals(mn.name) && CCL_HELPER_DESC.equals(mn.desc)) {
                hasHelper = true;
                break;
            }
        }
        MethodNode m0 = findMethod(cn, "lambda$fromSprite$0",
                "(" + ID_DESC + ID_DESC + ")Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;");
        MethodNode m1 = findMethod(cn, "lambda$fromSprite$1",
                "(" + ID_DESC + ")Lnet/minecraft/client/gui/render/TextureSetup;");

        int r0 = wrapCclLambda(m0);
        int r1 = wrapCclLambda(m1);
        int pending = r0 + r1;

        if (pending == 0 && hasHelper) {
            return 0;
        }
        if (pending == 2 && !hasHelper) {
            cn.methods.add(buildCclHelper());
            return 2;
        }
        throw new IllegalStateException("CCL Material: partial/unexpected state (pending="
                + pending + ", hasHelper=" + hasHelper + ")");
    }

    private static int wrapCclLambda(MethodNode mn) {
        int oldCount = 0;
        int newCount = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (!isGetAtlasOrThrow(n)) {
                continue;
            }
            AbstractInsnNode prev = prevReal(n);
            if (prev instanceof MethodInsnNode
                    && prev.getOpcode() == Opcodes.INVOKESTATIC
                    && CCL_MAT.equals(((MethodInsnNode) prev).owner)
                    && CCL_HELPER.equals(((MethodInsnNode) prev).name)
                    && CCL_HELPER_DESC.equals(((MethodInsnNode) prev).desc)) {
                newCount++;
            } else if (prev instanceof VarInsnNode
                    && prev.getOpcode() == Opcodes.ALOAD
                    && ((VarInsnNode) prev).var == 0) {
                mn.instructions.insertBefore(
                        n, new MethodInsnNode(Opcodes.INVOKESTATIC, CCL_MAT, CCL_HELPER, CCL_HELPER_DESC, false));
                oldCount++;
            }
        }
        if (oldCount == 0 && newCount == 1) {
            return 0;
        }
        if (oldCount == 1 && newCount == 0) {
            return 1;
        }
        throw new IllegalStateException("CCL " + mn.name + ": unexpected site count (old="
                + oldCount + ", new=" + newCount + ")");
    }

    private static MethodNode buildCclHelper() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                CCL_HELPER,
                CCL_HELPER_DESC,
                null,
                null);
        InsnList il = mn.instructions;
        LabelNode lNotNull = new LabelNode();
        LabelNode lReturnId = new LabelNode();

        // if (id == null) return null;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        // String path = id.getPath();
        il.add(lNotNull);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { ID_OWNER }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ID_OWNER, "getPath", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // if (path.startsWith("textures/atlas/") && path.endsWith(".png") && path.length() > 19)
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode("textures/atlas/"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR_OWNER, "startsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lReturnId));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode(".png"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR_OWNER, "endsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lReturnId));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR_OWNER, "length", "()I", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 19));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lReturnId));

        // return id.withPath(path.substring(15, path.length() - 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 15));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR_OWNER, "length", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR_OWNER, "substring", "(II)Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ID_OWNER, "withPath", "(Ljava/lang/String;)" + ID_DESC, false));
        il.add(new InsnNode(Opcodes.ARETURN));

        // return id;
        il.add(lReturnId);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { ID_OWNER, STR_OWNER }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }
}
"""


def _default_java() -> Path:
    env = os.environ.get("OALGO_JAVA_EXE")
    if env:
        return Path(env)
    exe = "java.exe" if os.name == "nt" else "java"
    bundled = CLIENT_DIR / "runtime" / "java-25" / "bin" / exe
    if bundled.is_file():
        return bundled
    found = shutil.which("java")
    return Path(found) if found else bundled


def _default_javac() -> Path:
    env = os.environ.get("OALGO_JAVAC_EXE")
    if env:
        return Path(env)
    exe = "javac.exe" if os.name == "nt" else "javac"
    homes: list[Path] = []
    if os.environ.get("JAVA_HOME"):
        homes.append(Path(os.environ["JAVA_HOME"]))
    for var in ("ProgramFiles", "ProgramW6432"):
        val = os.environ.get(var)
        if val:
            homes.extend(sorted((Path(val) / "Eclipse Adoptium").glob("jdk-2*"), reverse=True))
    for home in homes:
        cand = home / "bin" / exe
        if cand.is_file():
            return cand
    found = shutil.which("javac")
    return Path(found) if found else Path(exe)


def find_asm_jars(asm_dir: Path) -> list[Path]:
    needed = ("asm", "asm-tree")
    found: list[Path] = []
    for mod in needed:
        cands = sorted(asm_dir.glob(f"{mod}/*/{mod}-*.jar"))
        cands = [c for c in cands if not c.name.endswith(("-sources.jar", "-javadoc.jar"))]
        if not cands:
            cands = sorted(asm_dir.glob(f"{mod}-*.jar"))
            cands = [c for c in cands if not c.name.endswith(("-sources.jar", "-javadoc.jar"))]
        if not cands:
            raise FileNotFoundError(f"Could not locate OW2 {mod} jar under {asm_dir}")
        found.append(cands[-1])
    return found


def compile_asm_helper(work_dir: Path, asm_jars: list[Path], javac_exe: Path) -> Path:
    src_path = work_dir / "SwarmP2cAtlasIdAsmPatcher.java"
    out_dir = work_dir / "classes"
    out_dir.mkdir(parents=True, exist_ok=True)
    src_path.write_text(JAVA_ASM_SRC, encoding="utf-8", newline="\n")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    res = subprocess.run(
        [str(javac_exe), "--release", "21", "-cp", cp, "-d", str(out_dir), str(src_path)],
        capture_output=True,
    )
    if res.returncode != 0:
        msg = (res.stdout + res.stderr).decode("utf-8", "replace")
        raise RuntimeError(f"javac failed (rc={res.returncode}):\n{msg}")
    return out_dir


def _atomic_replace(src: Path, dst: Path, retries: int = 8) -> None:
    last_err: OSError | None = None
    for attempt in range(retries):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:
            last_err = exc
            time.sleep(0.15 * (attempt + 1))
    assert last_err is not None
    raise last_err


def _write_entry(
    zout: zipfile.ZipFile,
    zi: zipfile.ZipInfo,
    payload: bytes,
    modified: bool,
) -> None:
    zinfo = zipfile.ZipInfo(
        filename=zi.filename,
        date_time=FIXED_ZIP_TIME if modified else zi.date_time,
    )
    ctype = zipfile.ZIP_STORED if zi.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
    zinfo.compress_type = ctype
    zinfo.external_attr = zi.external_attr
    if not modified:
        zinfo.comment = zi.comment
        zinfo.extra = zi.extra
    if ctype == zipfile.ZIP_STORED:
        zinfo.file_size = len(payload)
        zinfo.CRC = zlib.crc32(payload) & 0xFFFFFFFF
        zout.writestr(zinfo, payload)
    else:
        zout.writestr(zinfo, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)


def _rewrite_zip_bytes(orig_bytes: bytes, updates: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    seen: set[str] = set()
    with (
        zipfile.ZipFile(io.BytesIO(orig_bytes), "r") as zin,
        zipfile.ZipFile(buf, "w") as zout,
    ):
        for zi in zin.infolist():
            name = zi.filename
            if SIG_RE.match(name):
                continue
            if name in updates:
                seen.add(name)
                _write_entry(zout, zi, updates[name], modified=True)
            else:
                _write_entry(zout, zi, zin.read(name), modified=False)
    missing = set(updates) - seen
    if missing:
        raise RuntimeError(f"Nested jar missing updated entries: {sorted(missing)}")
    return buf.getvalue()


def rewrite_outer_jar(jar_path: Path, direct_updates: dict[str, bytes], jij_updates: dict[str, dict[str, bytes]]) -> None:
    if jar_path.name not in OWNED_JARS:
        raise RuntimeError(f"Refusing to modify unowned jar: {jar_path.name}")
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        seen_direct: set[str] = set()
        seen_jij: set[str] = set()
        with (
            zipfile.ZipFile(jar_path, "r") as zin,
            zipfile.ZipFile(tmp_path, "w") as zout,
        ):
            for zi in zin.infolist():
                name = zi.filename
                if SIG_RE.match(name):
                    continue
                if name in direct_updates:
                    seen_direct.add(name)
                    _write_entry(zout, zi, direct_updates[name], modified=True)
                elif name in jij_updates:
                    seen_jij.add(name)
                    rebuilt = _rewrite_zip_bytes(zin.read(name), jij_updates[name])
                    _write_entry(zout, zi, rebuilt, modified=True)
                else:
                    _write_entry(zout, zi, zin.read(name), modified=False)
        missing_direct = set(direct_updates) - seen_direct
        missing_jij = set(jij_updates) - seen_jij
        if missing_direct or missing_jij:
            raise RuntimeError(
                f"{jar_path.name}: missing entries direct={sorted(missing_direct)} jij={sorted(missing_jij)}"
            )
        _atomic_replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def run_patcher(mods_dir: Path, apply: bool, asm_dir: Path, java_exe: Path, javac_exe: Path) -> int:
    asm_jars = find_asm_jars(asm_dir)
    if not java_exe.is_file():
        raise FileNotFoundError(f"java executable not found: {java_exe}")
    if not javac_exe.is_file():
        raise FileNotFoundError(f"javac executable not found: {javac_exe}")

    unique_jars = sorted(OWNED_JARS)
    missing_jars = [j for j in unique_jars if not (mods_dir / j).is_file()]
    if missing_jars:
        for mj in missing_jars:
            print(f"[MISS] {mj} not found in {mods_dir}", file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory(prefix="swarm_p2c_atlas_") as td:
        work_dir = Path(td)
        cls_out = compile_asm_helper(work_dir, asm_jars, javac_exe)
        cp = os.pathsep.join([str(cls_out), *(str(p) for p in asm_jars)])

        cli_args: list[str] = ["--apply" if apply else "--check"]
        key_to_file: dict[str, Path] = {}
        key_to_target: dict[str, tuple[str, str, str | None, str]] = {}

        # Extract all 11 target classes grouped by outer jar to open each jar once.
        by_jar: dict[str, list[tuple[str, str, str | None, str]]] = {}
        for t in TARGETS:
            by_jar.setdefault(t[1], []).append(t)

        for jar_name, items in by_jar.items():
            jar_path = mods_dir / jar_name
            with zipfile.ZipFile(jar_path, "r") as zf:
                names = set(zf.namelist())
                for t in items:
                    key, _, jij, cls_entry = t
                    if jij is None:
                        if cls_entry not in names:
                            raise RuntimeError(f"{jar_name}: missing {cls_entry}")
                        orig = zf.read(cls_entry)
                    else:
                        if jij not in names:
                            raise RuntimeError(f"{jar_name}: missing nested jar {jij}")
                        with zipfile.ZipFile(io.BytesIO(zf.read(jij)), "r") as sub:
                            if cls_entry not in set(sub.namelist()):
                                raise RuntimeError(f"{jar_name}!{jij}: missing {cls_entry}")
                            orig = sub.read(cls_entry)
                    tmp_cls = work_dir / f"{key}.class"
                    tmp_cls.write_bytes(orig)
                    key_to_file[key] = tmp_cls
                    key_to_target[key] = t
                    cli_args.extend([key, str(tmp_cls)])

        res = subprocess.run(
            [str(java_exe), "-cp", cp, "SwarmP2cAtlasIdAsmPatcher", *cli_args],
            capture_output=True,
        )
        stdout = res.stdout.decode("utf-8", "replace")
        stderr = res.stderr.decode("utf-8", "replace")
        if res.returncode != 0:
            raise RuntimeError(f"ASM helper failed (rc={res.returncode}):\n{stdout}{stderr}")

        direct_by_jar: dict[str, dict[str, bytes]] = {}
        jij_by_jar: dict[str, dict[str, dict[str, bytes]]] = {}
        problems = 0
        patched_sites = 0

        for line in stdout.splitlines():
            parts = line.strip().split("|")
            if len(parts) < 2:
                continue
            status, key = parts[0], parts[1]
            _, jar_name, jij, cls_entry = key_to_target[key]
            loc = f"{jar_name}!{jij} :: {cls_entry}" if jij else f"{jar_name} :: {cls_entry}"
            if status == "OK":
                print(f"[{'SKIP' if apply else 'OK':5s}] {loc}")
            elif status == "PENDING":
                cnt = int(parts[2])
                print(f"[FAIL ] {loc} ({cnt} site(s) pending)")
                problems += cnt
            elif status == "PATCHED":
                cnt = int(parts[2])
                patched_sites += cnt
                new_bytes = key_to_file[key].read_bytes()
                if jij is None:
                    direct_by_jar.setdefault(jar_name, {})[cls_entry] = new_bytes
                else:
                    jij_by_jar.setdefault(jar_name, {}).setdefault(jij, {})[cls_entry] = new_bytes
                print(f"[PATCH] {loc} ({cnt} site(s))")
            else:
                raise RuntimeError(f"Unexpected ASM helper output line: {line!r}")

        if apply:
            jars_to_write = sorted(set(direct_by_jar) | set(jij_by_jar))
            for jar_name in jars_to_write:
                rewrite_outer_jar(
                    mods_dir / jar_name,
                    direct_by_jar.get(jar_name, {}),
                    jij_by_jar.get(jar_name, {}),
                )
            print(
                f"SUMMARY: applied {patched_sites} site(s) across "
                f"{len(jars_to_write)}/{len(unique_jars)} jar(s) in {mods_dir}"
            )
            return 0

        print(f"Checked {len(unique_jars)} jar(s) ({len(TARGETS)} class(es)): {problems} problem(s).")
        return 0 if problems == 0 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Swarm Phase 2c (#329) AtlasManager.getAtlasOrThrow ASM patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently.")
    mode.add_argument("--check", action="store_true", help="Verify patches without modifying jars.")
    parser.add_argument("mods_dir", nargs="?", default=str(DEFAULT_MODS_DIR), help="Mods directory.")
    parser.add_argument("--asm-dir", default=str(DEFAULT_ASM_DIR), help="OW2 ASM 9.x libraries directory.")
    parser.add_argument("--java", default=str(_default_java()), help="Java 21+ executable.")
    parser.add_argument("--javac", default=str(_default_javac()), help="javac executable (JDK 21+).")
    args = parser.parse_args(argv)

    mods_dir = Path(args.mods_dir)
    if not mods_dir.is_dir():
        print(f"Mods directory not found: {mods_dir}", file=sys.stderr)
        return 1
    return run_patcher(
        mods_dir=mods_dir,
        apply=args.apply,
        asm_dir=Path(args.asm_dir),
        java_exe=Path(args.java),
        javac_exe=Path(args.javac),
    )


if __name__ == "__main__":
    raise SystemExit(main())
