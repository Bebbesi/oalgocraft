#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for v1.0.21 entity, block entity,
EntityRenderer, and JEI startup heap fixes across 9 MC 26.4 JARs.

All 13 modified classes are written with ClassWriter.COMPUTE_MAXS (never
COMPUTE_FRAMES) plus explicit FrameNodes strictly in newly added helper/rewritten
methods so every untouched method preserves its original StackMapTable verbatim.

1. Mekanism-Suite-26.4.jar (13 P0 BlockEntity <init> crashes):
   - com/jerry/mekextras/mixin/MixinTileEntityDigitalMiner.mixinGetTicksRequired:
     Route getComponent().getInstalledTypes() through oalgo$safeInstalledTypes(...)
     returning Collections.emptySet() if upgradeComponent is null during <init>.
   - com/jerry/mekextras/common/tile/TileEntityExtraChemicalTank.<init> (4 tanks):
     Switch setupIOConfig from stale 3-arg (type, tank, RelativeSide.FRONT) to
     2-arg (type, tank), fixing RelativeSide -> IChemicalTank ClassCastException.
   - com/jerry/mekextras/common/tile/TileEntityExtraEnergyCube.<init> (4 cubes):
     Switch setupIOConfig from stale 3-arg (type, container, RelativeSide.FRONT)
     to 2-arg (type, container), fixing RelativeSide -> IEnergyContainer CCE.
   - com/jerry/mekextras/common/capabilities/fluid/ExtraFluidTankFluidTank.lambda$new$0 (4 tanks):
     Resolve FTTier via ExtraAttribute.getAdvancedTier(tile.getBlockHolder(), FTTier.class)
     when tile.tier is still null during super.<init> -> getInitialFluidTanks.
2. ironfurnaces-neoforge-26.4-4.4.2.jar (13 P0 furnace newBlockEntity NPEs):
   - ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase (26 sites):
     Route ModConfigSpec$IntValue.get() through oalgo$safeGet(...) fallback to
     getDefault() when the SERVER config spec is not yet built.
3. ArsNouveau-Suite-26.4.jar (3 P0 spell projectile extractEntity NPEs + 1 lightning tick crash):
   - com/hollingsworth/arsnouveau/common/entity/EntityProjectileSpell.registerControllers:
     Route modelProperty.selectedResource.animationConfig() through oalgo$safeAnimConfig(...)
     returning null if modelProperty or selectedResource is null.
   - com/hollingsworth/arsnouveau/common/entity/LightningEntity.getDamage (3 sites):
     Guard ItemAccess.forStack(stack) and ItemStack.getCapability(...) against empty stacks.
4. eternalstarlight-26.4.jar (eternal_starlight:painting client + server create crash):
   - cn/leolezury/eternalstarlight/common/entity/misc/ESPainting.defineSynchedData:
     Invoke super.defineSynchedData(builder) so HangingEntity defines synched data value 8.
5. Create-Suite-26.4.jar (createbionics:replete EntityRenderDispatcher.submit NaN clamp crash):
   - net/dshbwlto/createbionics/entity/client/replete/RepleteModel.setupAnim (18 sites):
     Route Mth.approachDegrees(FFF)F through oalgo$safeApproachDegrees(FFF)F to sanitize
     NaN / non-finite / negative step values before Math.clamp.
6. JEI-Suite-26.4.jar (-Xmx8G laptop JEI startup Full GC cap):
   - mezz/jei/common/ingredients/itemStacks/TypedItemStack.<clinit>:
     Add .maximumSize(8192L) to CACHE right after .concurrencyLevel(1) so dense JEI
     startup recipe bursts cannot accumulate unbounded ItemStacks within the 5s TTL.
7. ImmersiveEngineering-Suite-26.4.jar (revolver_shot_flare P1 client tick NPE):
   - blusunrize/immersiveengineering/common/entities/RevolvershotFlareEntity.getColour:
     Fallback to Color4.WHITE when BulletData has no FLARE_TYPE payload.
8. Aquaculture-26.4-2.10.2.jar (aquaculture:bobber P1 extractEntity + tick NPE):
   - com/teammetallurgy/aquaculture/entity/AquaFishingHookEntity.hasHook:
     Route through oalgo$hasHook(Hook) checking h != null && h != Hooks.EMPTY.
9. AlexsMobs-Suite-26.4.jar (alexsmobs:tendon_segment P1 tick NPE):
   - com/github/alexthe666/alexsmobs/entity/EntityTendonSegment (2 sites):
     Guard Level.getPlayerByUUID(UUID) against null UUID in updateLastTendon and onJoinWorld.

Strict bytecode precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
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

MEKANISM_CLASSES = (
    "com/jerry/mekextras/mixin/MixinTileEntityDigitalMiner.class",
    "com/jerry/mekextras/common/tile/TileEntityExtraChemicalTank.class",
    "com/jerry/mekextras/common/tile/TileEntityExtraEnergyCube.class",
    "com/jerry/mekextras/common/capabilities/fluid/ExtraFluidTankFluidTank.class",
)
IRONFURNACES_CLASSES = (
    "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase.class",
)
ARS_CLASSES = (
    "com/hollingsworth/arsnouveau/common/entity/EntityProjectileSpell.class",
    "com/hollingsworth/arsnouveau/common/entity/LightningEntity.class",
)
ETERNALSTARLIGHT_CLASSES = (
    "cn/leolezury/eternalstarlight/common/entity/misc/ESPainting.class",
)
CREATE_CLASSES = (
    "net/dshbwlto/createbionics/entity/client/replete/RepleteModel.class",
)
JEI_CLASSES = (
    "mezz/jei/common/ingredients/itemStacks/TypedItemStack.class",
)
IE_CLASSES = (
    "blusunrize/immersiveengineering/common/entities/RevolvershotFlareEntity.class",
)
AQUACULTURE_CLASSES = (
    "com/teammetallurgy/aquaculture/entity/AquaFishingHookEntity.class",
)
ALEXSMOBS_CLASSES = (
    "com/github/alexthe666/alexsmobs/entity/EntityTendonSegment.class",
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21EntityBlockFixesPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: V21EntityBlockFixesPatcher <check|apply> <target> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean checkOnly = "check".equals(args[0]);
        String target = args[1];
        Path inDir = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        Files.createDirectories(outDir);

        int pending = switch (target) {
            case "mekanism" -> patchMekanism(inDir, outDir, checkOnly);
            case "ironfurnaces" -> patchIronFurnacesTile(inDir, outDir, checkOnly);
            case "ars" -> patchArsNouveau(inDir, outDir, checkOnly);
            case "eternalstarlight" -> patchEternalStarlight(inDir, outDir, checkOnly);
            case "create" -> patchCreateReplete(inDir, outDir, checkOnly);
            case "jei" -> patchJeiMaxSize(inDir, outDir, checkOnly);
            case "ie" -> patchIeFlare(inDir, outDir, checkOnly);
            case "aquaculture" -> patchAquaculture(inDir, outDir, checkOnly);
            case "alexsmobs" -> patchAlexsMobs(inDir, outDir, checkOnly);
            default -> {
                System.err.println("Unknown target: " + target);
                System.exit(RC_PRECOND_FAIL);
                yield 0;
            }
        };
        System.out.println("CLASS_PENDING=" + pending);
        if (checkOnly && pending > 0) {
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    private static ClassNode readClass(Path inDir, String rel) throws Exception {
        Path p = inDir.resolve(rel);
        if (!Files.isRegularFile(p)) {
            System.err.println("PRECOND_FAIL: missing class " + rel);
            System.exit(RC_PRECOND_FAIL);
        }
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void writeClassPreserveFrames(Path inDir, Path outDir, String rel, ClassNode cn) throws Exception {
        // Never use COMPUTE_FRAMES (which degrades unknown MC supertypes in untouched
        // methods to java/lang/Object and causes VerifyError). COMPUTE_MAXS preserves
        // every existing StackMapTable FrameNode verbatim while computing exact maxs.
        ClassReader orig = new ClassReader(Files.readAllBytes(inDir.resolve(rel)));
        ClassWriter cw = new ClassWriter(orig, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dst = outDir.resolve(rel);
        Files.createDirectories(dst.getParent());
        Files.write(dst, cw.toByteArray());
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn != null ? insn.getPrevious() : null;
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn != null ? insn.getNext() : null;
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    // =========================================================================
    // 1. Mekanism-Suite (13 BlockEntity <init> crashes across 4 classes)
    // =========================================================================
    private static int patchMekanism(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        int pending = 0;
        pending += patchMekDigitalMinerMixin(inDir, outDir, checkOnly);
        pending += patchMekExtraSetupIO(
                inDir, outDir,
                "com/jerry/mekextras/common/tile/TileEntityExtraChemicalTank.class",
                "CHEMICAL", checkOnly);
        pending += patchMekExtraSetupIO(
                inDir, outDir,
                "com/jerry/mekextras/common/tile/TileEntityExtraEnergyCube.class",
                "ENERGY", checkOnly);
        pending += patchMekExtraFluidTankTier(inDir, outDir, checkOnly);
        return pending;
    }

    private static int patchMekDigitalMinerMixin(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "com/jerry/mekextras/mixin/MixinTileEntityDigitalMiner.class";
        String compType = "mekanism/common/tile/component/TileComponentUpgrade";
        String helperName = "oalgo$safeInstalledTypes";
        String helperDesc = "(L" + compType + ";)Ljava/util/Set;";

        ClassNode cn = readClass(inDir, rel);
        MethodNode mn = findMethod(cn, "mixinGetTicksRequired",
                "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: MixinTileEntityDigitalMiner missing mixinGetTicksRequired");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean hasHelper = findMethod(cn, helperName, helperDesc) != null;
        MethodInsnNode rawCall = null;
        int patchedCalls = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi.owner.equals(compType)
                        && mi.name.equals("getInstalledTypes")
                        && mi.desc.equals("()Ljava/util/Set;")) {
                    rawCall = mi;
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals(cn.name)
                        && mi.name.equals(helperName)
                        && mi.desc.equals(helperDesc)) {
                    patchedCalls++;
                }
            }
        }
        if (hasHelper && rawCall == null && patchedCalls == 1) {
            return 0;
        }
        if (hasHelper || patchedCalls > 0 || rawCall == null) {
            System.err.println("PRECOND_FAIL: MixinTileEntityDigitalMiner getInstalledTypes mismatch");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            return 1;
        }

        // private static Set oalgo$safeInstalledTypes(TileComponentUpgrade comp) {
        //     if (comp == null) return Collections.emptySet();
        //     return comp.getInstalledTypes();
        // }
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
        LabelNode notNull = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, notNull));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                "java/util/Collections", "emptySet", "()Ljava/util/Set;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(notNull);
        h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, compType, "getInstalledTypes", "()Ljava/util/Set;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);

        mn.instructions.set(rawCall, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));
        writeClassPreserveFrames(inDir, outDir, rel, cn);
        return 1;
    }

    private static int patchMekExtraSetupIO(
            Path inDir, Path outDir, String rel, String transmissionField, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(inDir, rel);
        MethodNode ctor = findMethod(cn, "<init>",
                "(Lnet/minecraft/core/Holder;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V");
        if (ctor == null) {
            System.err.println("PRECOND_FAIL: " + rel + " missing <init>");
            System.exit(RC_PRECOND_FAIL);
        }

        String cfgOwner = "mekanism/common/tile/component/TileComponentConfig";
        String badDesc = "(Lmekanism/common/lib/transmitter/TransmissionType;Ljava/lang/Object;Ljava/lang/Object;)Lmekanism/common/tile/component/config/ConfigInfo;";
        String goodDesc = "(Lmekanism/common/lib/transmitter/TransmissionType;Ljava/lang/Object;)Lmekanism/common/tile/component/config/ConfigInfo;";

        MethodInsnNode badCall = null;
        FieldInsnNode frontLoad = null;
        boolean alreadyFixed = false;
        for (AbstractInsnNode insn = ctor.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(cfgOwner)
                    && mi.name.equals("setupIOConfig")) {
                if (mi.desc.equals(badDesc)) {
                    AbstractInsnNode prev = prevReal(mi);
                    if (prev instanceof FieldInsnNode fi
                            && fi.getOpcode() == Opcodes.GETSTATIC
                            && fi.owner.equals("mekanism/api/RelativeSide")
                            && fi.name.equals("FRONT")) {
                        badCall = mi;
                        frontLoad = fi;
                    }
                } else if (mi.desc.equals(goodDesc)) {
                    AbstractInsnNode scan = prevReal(mi);
                    for (int k = 0; k < 6 && scan != null; k++, scan = prevReal(scan)) {
                        if (scan instanceof FieldInsnNode tfi
                                && tfi.owner.equals("mekanism/common/lib/transmitter/TransmissionType")
                                && tfi.name.equals(transmissionField)) {
                            alreadyFixed = true;
                            break;
                        }
                    }
                }
            }
        }
        if (alreadyFixed && badCall == null) {
            return 0;
        }
        if (badCall == null || frontLoad == null) {
            System.err.println("PRECOND_FAIL: " + rel + " setupIOConfig(..., RelativeSide.FRONT) anchor not found");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            return 1;
        }

        ctor.instructions.remove(frontLoad);
        badCall.desc = goodDesc;
        writeClassPreserveFrames(inDir, outDir, rel, cn);
        return 1;
    }

    private static int patchMekExtraFluidTankTier(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "com/jerry/mekextras/common/capabilities/fluid/ExtraFluidTankFluidTank.class";
        ClassNode cn = readClass(inDir, rel);
        MethodNode lam = findMethod(cn, "lambda$new$0",
                "(Lcom/jerry/mekextras/common/tile/TileEntityExtraFluidTank;)J");
        if (lam == null) {
            System.err.println("PRECOND_FAIL: ExtraFluidTankFluidTank missing lambda$new$0");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean hasFallback = false;
        FieldInsnNode getTier = null;
        for (AbstractInsnNode insn = lam.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.owner.equals("com/jerry/mekextras/common/block/attribute/ExtraAttribute")
                    && mi.name.equals("getAdvancedTier")) {
                hasFallback = true;
            }
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETFIELD
                    && fi.owner.equals("com/jerry/mekextras/common/tile/TileEntityExtraFluidTank")
                    && fi.name.equals("tier")) {
                getTier = fi;
            }
        }
        if (hasFallback) {
            return 0;
        }
        if (getTier == null) {
            System.err.println("PRECOND_FAIL: ExtraFluidTankFluidTank.lambda$new$0 missing tier GETFIELD");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            return 1;
        }

        InsnList body = new InsnList();
        LabelNode hasTier = new LabelNode();
        body.add(new VarInsnNode(Opcodes.ALOAD, 0));
        body.add(new FieldInsnNode(Opcodes.GETFIELD,
                "com/jerry/mekextras/common/tile/TileEntityExtraFluidTank",
                "tier", "Lcom/jerry/mekextras/common/tier/FTTier;"));
        body.add(new InsnNode(Opcodes.DUP));
        body.add(new JumpInsnNode(Opcodes.IFNONNULL, hasTier));
        body.add(new InsnNode(Opcodes.POP));
        body.add(new VarInsnNode(Opcodes.ALOAD, 0));
        body.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "com/jerry/mekextras/common/tile/TileEntityExtraFluidTank",
                "getBlockHolder", "()Lnet/minecraft/core/Holder;", false));
        body.add(new LdcInsnNode(Type.getObjectType("com/jerry/mekextras/common/tier/FTTier")));
        body.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                "com/jerry/mekextras/common/block/attribute/ExtraAttribute",
                "getAdvancedTier",
                "(Lnet/minecraft/core/Holder;Ljava/lang/Class;)Lcom/jerry/mekextras/api/tier/IAdvancedTier;",
                true));
        body.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/jerry/mekextras/common/tier/FTTier"));
        body.add(hasTier);
        body.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"com/jerry/mekextras/common/tier/FTTier"}));
        body.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "com/jerry/mekextras/common/tier/FTTier", "getStorage", "()I", false));
        body.add(new InsnNode(Opcodes.I2L));
        body.add(new InsnNode(Opcodes.LRETURN));
        lam.instructions.clear();
        lam.instructions.add(body);
        lam.tryCatchBlocks.clear();
        lam.localVariables = null;

        writeClassPreserveFrames(inDir, outDir, rel, cn);
        return 1;
    }

    // =========================================================================
    // 2. IronFurnaces: BlockIronFurnaceTileBase safe IntValue.get() (26 sites)
    // =========================================================================
    private static int patchIronFurnacesTile(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase.class";
        String intValOwner = "net/neoforged/neoforge/common/ModConfigSpec$IntValue";
        String helperName = "oalgo$safeGet";
        String helperDesc = "(L" + intValOwner + ";)Ljava/lang/Object;";
        int expectedSites = 26;

        ClassNode cn = readClass(inDir, rel);
        boolean hasHelper = findMethod(cn, helperName, helperDesc) != null;

        List<AbstractMap.SimpleEntry<MethodNode, MethodInsnNode>> rawSites = new ArrayList<>();
        int patchedSites = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(helperName) && mn.desc.equals(helperDesc)) {
                continue;
            }
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi) {
                    if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && mi.owner.equals(intValOwner)
                            && mi.name.equals("get")
                            && mi.desc.equals("()Ljava/lang/Object;")) {
                        rawSites.add(new AbstractMap.SimpleEntry<>(mn, mi));
                    } else if (mi.getOpcode() == Opcodes.INVOKESTATIC
                            && mi.owner.equals(cn.name)
                            && mi.name.equals(helperName)
                            && mi.desc.equals(helperDesc)) {
                        patchedSites++;
                    }
                }
            }
        }

        if (hasHelper && rawSites.isEmpty() && patchedSites == expectedSites) {
            return 0;
        }
        if (hasHelper || patchedSites > 0 || rawSites.size() != expectedSites) {
            System.err.println("PRECOND_FAIL: BlockIronFurnaceTileBase IntValue.get sites mismatch (raw="
                    + rawSites.size() + ", patched=" + patchedSites + ", expected=" + expectedSites + ")");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            return 1;
        }

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
        InsnList hi = helper.instructions;
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();
        helper.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, "java/lang/Throwable"));
        hi.add(tryStart);
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, intValOwner, "get", "()Ljava/lang/Object;", false));
        hi.add(tryEnd);
        hi.add(new InsnNode(Opcodes.ARETURN));
        hi.add(catchHandler);
        hi.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, intValOwner, "getDefault", "()Ljava/lang/Object;", false));
        hi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        for (var e : rawSites) {
            e.getKey().instructions.set(e.getValue(),
                    new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));
        }

        writeClassPreserveFrames(inDir, outDir, rel, cn);
        return 1;
    }

    // =========================================================================
    // 3. ArsNouveau-Suite: EntityProjectileSpell + LightningEntity
    // =========================================================================
    private static int patchArsNouveau(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        int pending = 0;
        pending += patchArsProjectileSpell(inDir, outDir, checkOnly);
        pending += patchArsLightning(inDir, outDir, checkOnly);
        return pending;
    }

    private static int patchArsProjectileSpell(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "com/hollingsworth/arsnouveau/common/entity/EntityProjectileSpell.class";
        String mpType = "com/hollingsworth/arsnouveau/api/particle/configurations/properties/ModelProperty";
        String modelType = mpType + "$Model";
        String animType = mpType + "$AnimationConfig";
        String helperName = "oalgo$safeAnimConfig";
        String helperDesc = "(L" + mpType + ";)L" + animType + ";";

        ClassNode cn = readClass(inDir, rel);
        MethodNode mn = findMethod(cn, "registerControllers",
                "(Lcom/geckolib/animatable/manager/AnimatableManager$ControllerRegistrar;)V");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: EntityProjectileSpell missing registerControllers");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean hasHelper = findMethod(cn, helperName, helperDesc) != null;
        FieldInsnNode getSelected = null;
        MethodInsnNode getAnim = null;
        int patchedCalls = 0;

        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETFIELD
                    && fi.owner.equals(mpType)
                    && fi.name.equals("selectedResource")) {
                AbstractInsnNode next = nextReal(fi);
                if (next instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi.owner.equals(modelType)
                        && mi.name.equals("animationConfig")
                        && mi.desc.equals("()L" + animType + ";")) {
                    getSelected = fi;
                    getAnim = mi;
                }
            } else if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(cn.name)
                    && mi.name.equals(helperName)
                    && mi.desc.equals(helperDesc)) {
                patchedCalls++;
            }
        }
        if (hasHelper && getSelected == null && patchedCalls == 1) {
            return 0;
        }
        if (hasHelper || patchedCalls > 0 || getSelected == null || getAnim == null) {
            System.err.println("PRECOND_FAIL: EntityProjectileSpell.registerControllers anchor mismatch");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            return 1;
        }

        // private static AnimationConfig oalgo$safeAnimConfig(ModelProperty p) {
        //     if (p == null) return null;
        //     ModelProperty.Model m = p.selectedResource;
        //     if (m == null) return null;
        //     return m.animationConfig();
        // }
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
        LabelNode retNull = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, mpType, "selectedResource", "L" + modelType + ";"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, new LabelNode()));
        // Simpler: store into local 1 to keep single F_SAME label
        h.instructions.clear();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, mpType, "selectedResource", "L" + modelType + ";"));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, modelType, "animationConfig", "()L" + animType + ";", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(retNull);
        h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);

        mn.instructions.set(getSelected, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));
        mn.instructions.remove(getAnim);

        writeClassPreserveFrames(inDir, outDir, rel, cn);
        return 1;
    }

    private static int patchArsLightning(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "com/hollingsworth/arsnouveau/common/entity/LightningEntity.class";
        ClassNode cn = readClass(inDir, rel);
        MethodNode mn = findMethod(cn, "getDamage", "(Lnet/minecraft/world/entity/Entity;)F");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: LightningEntity missing getDamage(Entity)F");
            System.exit(RC_PRECOND_FAIL);
        }

        String hForStack = "oalgo$safeForStack";
        String dForStack = "(Lnet/minecraft/world/item/ItemStack;)Lnet/neoforged/neoforge/transfer/access/ItemAccess;";
        String hGetCap = "oalgo$safeGetCap";
        String dGetCap = "(Lnet/minecraft/world/item/ItemStack;Lnet/neoforged/neoforge/capabilities/ItemCapability;Ljava/lang/Object;)Ljava/lang/Object;";

        boolean hasH1 = findMethod(cn, hForStack, dForStack) != null;
        boolean hasH2 = findMethod(cn, hGetCap, dGetCap) != null;

        List<MethodInsnNode> rawForStack = new ArrayList<>();
        List<MethodInsnNode> rawGetCap = new ArrayList<>();
        int patchedForStack = 0;
        int patchedGetCap = 0;

        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals("net/neoforged/neoforge/transfer/access/ItemAccess")
                        && mi.name.equals("forStack")
                        && mi.desc.equals(dForStack)) {
                    rawForStack.add(mi);
                } else if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi.owner.equals("net/minecraft/world/item/ItemStack")
                        && mi.name.equals("getCapability")
                        && mi.desc.equals("(Lnet/neoforged/neoforge/capabilities/ItemCapability;Ljava/lang/Object;)Ljava/lang/Object;")) {
                    rawGetCap.add(mi);
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && mi.owner.equals(cn.name) && mi.name.equals(hForStack)) {
                    patchedForStack++;
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && mi.owner.equals(cn.name) && mi.name.equals(hGetCap)) {
                    patchedGetCap++;
                }
            }
        }

        if (hasH1 && hasH2 && rawForStack.isEmpty() && rawGetCap.isEmpty()
                && patchedForStack == 3 && patchedGetCap == 3) {
            return 0;
        }
        if (hasH1 || hasH2 || patchedForStack > 0 || patchedGetCap > 0
                || rawForStack.size() != 3 || rawGetCap.size() != 3) {
            System.err.println("PRECOND_FAIL: LightningEntity.getDamage unexpected sites (forStack="
                    + rawForStack.size() + ", getCap=" + rawGetCap.size() + ")");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            return 1;
        }

        MethodNode m1 = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, hForStack, dForStack, null, null);
        LabelNode m1Empty = new LabelNode();
        m1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m1.instructions.add(new JumpInsnNode(Opcodes.IFNULL, m1Empty));
        m1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m1.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        m1.instructions.add(new JumpInsnNode(Opcodes.IFNE, m1Empty));
        m1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m1.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                "net/neoforged/neoforge/transfer/access/ItemAccess", "forStack", dForStack, true));
        m1.instructions.add(new InsnNode(Opcodes.ARETURN));
        m1.instructions.add(m1Empty);
        m1.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m1.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        m1.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(m1);

        MethodNode m2 = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, hGetCap, dGetCap, null, null);
        LabelNode m2Null = new LabelNode();
        m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m2.instructions.add(new JumpInsnNode(Opcodes.IFNULL, m2Null));
        m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m2.instructions.add(new JumpInsnNode(Opcodes.IFNULL, m2Null));
        m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m2.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        m2.instructions.add(new JumpInsnNode(Opcodes.IFNE, m2Null));
        m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m2.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/item/ItemStack", "getCapability",
                "(Lnet/neoforged/neoforge/capabilities/ItemCapability;Ljava/lang/Object;)Ljava/lang/Object;", false));
        m2.instructions.add(new InsnNode(Opcodes.ARETURN));
        m2.instructions.add(m2Null);
        m2.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m2.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        m2.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(m2);

        for (MethodInsnNode mi : rawForStack) {
            mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hForStack, dForStack, false));
        }
        for (MethodInsnNode mi : rawGetCap) {
            mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hGetCap, dGetCap, false));
        }

        writeClassPreserveFrames(inDir, outDir, rel, cn);
        return 1;
    }

    // =========================================================================
    // 4. EternalStarlight: ESPainting.defineSynchedData missing super call
    // =========================================================================
    private static int patchEternalStarlight(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "cn/leolezury/eternalstarlight/common/entity/misc/ESPainting.class";
        String superOwner = "net/minecraft/world/entity/decoration/HangingEntity";
        String mDesc = "(Lnet/minecraft/network/syncher/SynchedEntityData$Builder;)V";

        ClassNode cn = readClass(inDir, rel);
        if (!superOwner.equals(cn.superName)) {
            System.err.println("PRECOND_FAIL: ESPainting superclass mismatch: " + cn.superName);
            System.exit(RC_PRECOND_FAIL);
        }
        MethodNode mn = findMethod(cn, "defineSynchedData", mDesc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: ESPainting missing defineSynchedData");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean hasSuper = false;
        boolean hasDataVariant = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && mi.owner.equals(superOwner)
                    && mi.name.equals("defineSynchedData")
                    && mi.desc.equals(mDesc)) {
                hasSuper = true;
            }
            if (insn instanceof FieldInsnNode fi && fi.name.equals("DATA_VARIANT")) {
                hasDataVariant = true;
            }
        }
        if (!hasDataVariant) {
            System.err.println("PRECOND_FAIL: ESPainting.defineSynchedData missing DATA_VARIANT");
            System.exit(RC_PRECOND_FAIL);
        }
        if (hasSuper) {
            return 0;
        }
        if (checkOnly) {
            return 1;
        }

        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
        call.add(new VarInsnNode(Opcodes.ALOAD, 1));
        call.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, superOwner, "defineSynchedData", mDesc, false));
        mn.instructions.insert(call);

        writeClassPreserveFrames(inDir, outDir, rel, cn);
        return 1;
    }

    // =========================================================================
    // 5. Create-Suite: RepleteModel.setupAnim NaN-safe Mth.approachDegrees (18 sites)
    // =========================================================================
    private static int patchCreateReplete(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "net/dshbwlto/createbionics/entity/client/replete/RepleteModel.class";
        String helperName = "oalgo$safeApproachDegrees";
        String helperDesc = "(FFF)F";
        int expectedSites = 18;

        ClassNode cn = readClass(inDir, rel);
        MethodNode mn = findMethod(cn, "setupAnim",
                "(Lnet/dshbwlto/createbionics/entity/client/replete/RepleteRenderState;)V");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: RepleteModel missing setupAnim");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean hasHelper = findMethod(cn, helperName, helperDesc) != null;
        List<MethodInsnNode> rawSites = new ArrayList<>();
        int patchedSites = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC && mi.desc.equals(helperDesc)) {
                if (mi.owner.equals("net/minecraft/util/Mth") && mi.name.equals("approachDegrees")) {
                    rawSites.add(mi);
                } else if (mi.owner.equals(cn.name) && mi.name.equals(helperName)) {
                    patchedSites++;
                }
            }
        }

        if (hasHelper && rawSites.isEmpty() && patchedSites == expectedSites) {
            return 0;
        }
        if (hasHelper || patchedSites > 0 || rawSites.size() != expectedSites) {
            System.err.println("PRECOND_FAIL: RepleteModel.setupAnim approachDegrees mismatch (raw="
                    + rawSites.size() + ", patched=" + patchedSites + ", expected=" + expectedSites + ")");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            return 1;
        }

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
        LabelNode lCurOk = new LabelNode();
        LabelNode lTgtOk = new LabelNode();
        LabelNode lStepZero = new LabelNode();
        LabelNode lStepOk = new LabelNode();
        InsnList hi = h.instructions;

        hi.add(new VarInsnNode(Opcodes.FLOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Float", "isFinite", "(F)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFNE, lCurOk));
        hi.add(new InsnNode(Opcodes.FCONST_0));
        hi.add(new VarInsnNode(Opcodes.FSTORE, 0));
        hi.add(lCurOk);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));

        hi.add(new VarInsnNode(Opcodes.FLOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Float", "isFinite", "(F)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFNE, lTgtOk));
        hi.add(new VarInsnNode(Opcodes.FLOAD, 0));
        hi.add(new VarInsnNode(Opcodes.FSTORE, 1));
        hi.add(lTgtOk);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));

        hi.add(new VarInsnNode(Opcodes.FLOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Float", "isFinite", "(F)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lStepZero));
        hi.add(new VarInsnNode(Opcodes.FLOAD, 2));
        hi.add(new InsnNode(Opcodes.FCONST_0));
        hi.add(new InsnNode(Opcodes.FCMPG));
        hi.add(new JumpInsnNode(Opcodes.IFGE, lStepOk));
        hi.add(lStepZero);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hi.add(new InsnNode(Opcodes.FCONST_0));
        hi.add(new VarInsnNode(Opcodes.FSTORE, 2));
        hi.add(lStepOk);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));

        hi.add(new VarInsnNode(Opcodes.FLOAD, 0));
        hi.add(new VarInsnNode(Opcodes.FLOAD, 1));
        hi.add(new VarInsnNode(Opcodes.FLOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "approachDegrees", "(FFF)F", false));
        hi.add(new InsnNode(Opcodes.FRETURN));
        cn.methods.add(h);

        for (MethodInsnNode mi : rawSites) {
            mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));
        }

        writeClassPreserveFrames(inDir, outDir, rel, cn);
        return 1;
    }

    // =========================================================================
    // 6. JEI-Suite: TypedItemStack.<clinit> add .maximumSize(8192L)
    // =========================================================================
    private static int patchJeiMaxSize(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "mezz/jei/common/ingredients/itemStacks/TypedItemStack.class";
        ClassNode cn = readClass(inDir, rel);
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            System.err.println("PRECOND_FAIL: TypedItemStack missing <clinit>");
            System.exit(RC_PRECOND_FAIL);
        }

        MethodInsnNode concCall = null;
        boolean hasMaxSize = false;
        for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("com/google/common/cache/CacheBuilder")) {
                if (mi.name.equals("concurrencyLevel") && mi.desc.equals("(I)Lcom/google/common/cache/CacheBuilder;")) {
                    concCall = mi;
                } else if (mi.name.equals("maximumSize") && mi.desc.equals("(J)Lcom/google/common/cache/CacheBuilder;")) {
                    AbstractInsnNode prev = prevReal(mi);
                    if (prev instanceof LdcInsnNode ldc && Long.valueOf(8192L).equals(ldc.cst)) {
                        hasMaxSize = true;
                    }
                }
            }
        }
        if (concCall == null) {
            System.err.println("PRECOND_FAIL: TypedItemStack missing CacheBuilder.concurrencyLevel");
            System.exit(RC_PRECOND_FAIL);
        }
        if (hasMaxSize) {
            return 0;
        }
        if (checkOnly) {
            return 1;
        }

        InsnList ins = new InsnList();
        ins.add(new LdcInsnNode(8192L));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "com/google/common/cache/CacheBuilder",
                "maximumSize",
                "(J)Lcom/google/common/cache/CacheBuilder;",
                false));
        clinit.instructions.insert(concCall, ins);

        writeClassPreserveFrames(inDir, outDir, rel, cn);
        return 1;
    }

    // =========================================================================
    // 7. ImmersiveEngineering-Suite: RevolvershotFlareEntity.getColour fallback
    // =========================================================================
    private static int patchIeFlare(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "blusunrize/immersiveengineering/common/entities/RevolvershotFlareEntity.class";
        ClassNode cn = readClass(inDir, rel);
        MethodNode mn = findMethod(cn, "getColour", "()Lblusunrize/immersiveengineering/api/utils/Color4;");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: RevolvershotFlareEntity missing getColour");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean hasTryCatch = !mn.tryCatchBlocks.isEmpty();
        boolean hasGetFor = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.name.equals("getFor")) {
                hasGetFor = true;
            }
        }
        if (!hasGetFor) {
            System.err.println("PRECOND_FAIL: RevolvershotFlareEntity.getColour missing getFor");
            System.exit(RC_PRECOND_FAIL);
        }
        if (hasTryCatch) {
            return 0;
        }
        if (checkOnly) {
            return 1;
        }

        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();
        mn.instructions.insert(tryStart);
        mn.instructions.add(tryEnd);
        mn.instructions.add(catchHandler);
        mn.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC,
                "blusunrize/immersiveengineering/api/utils/Color4",
                "WHITE", "Lblusunrize/immersiveengineering/api/utils/Color4;"));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, "java/lang/Throwable"));

        writeClassPreserveFrames(inDir, outDir, rel, cn);
        return 1;
    }

    // =========================================================================
    // 8. Aquaculture: AquaFishingHookEntity.hasHook null-guard
    // =========================================================================
    private static int patchAquaculture(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "com/teammetallurgy/aquaculture/entity/AquaFishingHookEntity.class";
        String hookType = "com/teammetallurgy/aquaculture/api/fishing/Hook";
        String helperName = "oalgo$hasHook";
        String helperDesc = "(L" + hookType + ";)Z";

        ClassNode cn = readClass(inDir, rel);
        MethodNode mn = findMethod(cn, "hasHook", "()Z");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: AquaFishingHookEntity missing hasHook()Z");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean hasHelper = findMethod(cn, helperName, helperDesc) != null;
        boolean hasHookField = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETFIELD
                    && fi.name.equals("hook")
                    && fi.desc.equals("L" + hookType + ";")) {
                hasHookField = true;
            }
        }
        if (!hasHookField) {
            System.err.println("PRECOND_FAIL: AquaFishingHookEntity.hasHook missing hook GETFIELD");
            System.exit(RC_PRECOND_FAIL);
        }
        if (hasHelper) {
            return 0;
        }
        if (checkOnly) {
            return 1;
        }

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
        LabelNode retFalse = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC,
                "com/teammetallurgy/aquaculture/api/fishing/Hooks",
                "EMPTY", "L" + hookType + ";"));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, retFalse));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(retFalse);
        h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);

        mn.instructions.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "hook", "L" + hookType + ";"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        writeClassPreserveFrames(inDir, outDir, rel, cn);
        return 1;
    }

    // =========================================================================
    // 9. AlexsMobs: EntityTendonSegment null-safe Level.getPlayerByUUID (2 sites)
    // =========================================================================
    private static int patchAlexsMobs(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "com/github/alexthe666/alexsmobs/entity/EntityTendonSegment.class";
        String helperName = "oalgo$safeGetPlayerByUUID";
        String helperDesc = "(Lnet/minecraft/world/level/Level;Ljava/util/UUID;)Lnet/minecraft/world/entity/player/Player;";
        int expectedSites = 2;

        ClassNode cn = readClass(inDir, rel);
        boolean hasHelper = findMethod(cn, helperName, helperDesc) != null;

        List<AbstractMap.SimpleEntry<MethodNode, MethodInsnNode>> rawSites = new ArrayList<>();
        int patchedSites = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(helperName) && mn.desc.equals(helperDesc)) {
                continue;
            }
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi) {
                    if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && mi.owner.equals("net/minecraft/world/level/Level")
                            && mi.name.equals("getPlayerByUUID")
                            && mi.desc.equals("(Ljava/util/UUID;)Lnet/minecraft/world/entity/player/Player;")) {
                        rawSites.add(new AbstractMap.SimpleEntry<>(mn, mi));
                    } else if (mi.getOpcode() == Opcodes.INVOKESTATIC
                            && mi.owner.equals(cn.name)
                            && mi.name.equals(helperName)
                            && mi.desc.equals(helperDesc)) {
                        patchedSites++;
                    }
                }
            }
        }

        if (hasHelper && rawSites.isEmpty() && patchedSites == expectedSites) {
            return 0;
        }
        if (hasHelper || patchedSites > 0 || rawSites.size() != expectedSites) {
            System.err.println("PRECOND_FAIL: EntityTendonSegment getPlayerByUUID mismatch (raw="
                    + rawSites.size() + ", patched=" + patchedSites + ", expected=" + expectedSites + ")");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            return 1;
        }

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
        LabelNode lNull = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/level/Level",
                "getPlayerByUUID",
                "(Ljava/util/UUID;)Lnet/minecraft/world/entity/player/Player;",
                false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lNull);
        h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);

        for (var e : rawSites) {
            e.getKey().instructions.set(e.getValue(),
                    new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));
        }

        writeClassPreserveFrames(inDir, outDir, rel, cn);
        return 1;
    }
}
'''


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_java_tools() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        jh = pathlib.Path(java_home) / "bin"
        exe = ".exe" if os.name == "nt" else ""
        javac = jh / f"javac{exe}"
        java = jh / f"java{exe}"
        if javac.is_file() and java.is_file():
            return str(javac), str(java)
    javac = shutil.which("javac")
    java = shutil.which("java")
    if not javac or not java:
        raise RuntimeError("javac/java not found; set JAVA_HOME or PATH")
    return javac, java


def collect_asm_cp(asm_dir: pathlib.Path) -> str:
    jars = sorted(asm_dir.rglob("*.jar"))
    asm_jars = [str(p) for p in jars if "asm" in p.name.lower()]
    if not asm_jars:
        raise RuntimeError(f"No OW2 ASM jars found under {asm_dir}")
    return os.pathsep.join(asm_jars)


def compile_java_patcher(tmp_dir: pathlib.Path, asm_cp: str, javac: str) -> None:
    src = tmp_dir / "V21EntityBlockFixesPatcher.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    res = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(tmp_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(jar_path.suffix + ".tmp")
    with zipfile.ZipFile(jar_path, "r") as zin:
        entries: list[tuple[str, zipfile.ZipInfo, bytes]] = []
        seen: set[str] = set()
        for zi in zin.infolist():
            name = zi.filename
            if name in seen:
                continue
            seen.add(name)
            data = replacements[name] if name in replacements else zin.read(name)
            entries.append((name, zi, data))
        for name, data in replacements.items():
            if name not in seen:
                zi = zipfile.ZipInfo(name)
                zi.compress_type = zipfile.ZIP_DEFLATED
                entries.append((name, zi, data))
        entries.sort(key=lambda item: item[0])

        with zipfile.ZipFile(tmp_jar, "w") as zout:
            for name, orig_zi, data in entries:
                out_zi = zipfile.ZipInfo(name, date_time=ZIP_DT)
                is_dir = name.endswith("/")
                is_nested_jar = name.startswith("META-INF/jars/") and name.endswith(".jar")
                if is_dir or is_nested_jar or orig_zi.compress_type == zipfile.ZIP_STORED:
                    out_zi.compress_type = zipfile.ZIP_STORED
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                out_zi.external_attr = orig_zi.external_attr
                zout.writestr(out_zi, data)

    with zipfile.ZipFile(tmp_jar, "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            tmp_jar.unlink(missing_ok=True)
            raise RuntimeError(f"ZIP integrity check failed on {jar_path}: bad entry {bad}")
    os.replace(tmp_jar, jar_path)


def run_class_target(
    target: str,
    jar_path: pathlib.Path,
    class_entries: tuple[str, ...],
    check_only: bool,
    java_exe: str,
    cp: str,
    work_dir: pathlib.Path,
) -> int:
    in_dir = work_dir / f"{target}_in"
    out_dir = work_dir / f"{target}_out"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in class_entries:
            if rel not in names:
                print(f"[PRECOND_FAIL] {jar_path.name}: missing {rel}", file=sys.stderr)
                return 2
            dst = in_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(rel))

    mode = "check" if check_only else "apply"
    res = subprocess.run(
        [java_exe, "-cp", cp, "V21EntityBlockFixesPatcher", mode, target, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )
    if res.stderr:
        sys.stderr.write(res.stderr)
    if res.returncode == 2:
        return 2
    if check_only:
        return res.returncode
    if res.returncode != 0:
        print(f"[ERROR] java patcher failed for {target}: rc={res.returncode}", file=sys.stderr)
        return 2

    replacements: dict[str, bytes] = {}
    for rel in class_entries:
        patched = out_dir / rel
        if patched.is_file():
            replacements[rel] = patched.read_bytes()

    if replacements:
        rewrite_jar_deterministic(jar_path, replacements)
        print(f"[PATCHED] {jar_path.name} ({len(replacements)} class(es)) sha256={sha256_file(jar_path)}")
    else:
        print(f"[OK] {jar_path.name} already patched sha256={sha256_file(jar_path)}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="v1.0.21 Entity, BlockEntity, EntityRenderer & JEI Cap Patcher (MC 26.4)")
    ap.add_argument("--asm-dir", type=pathlib.Path, required=True, help="Directory containing OW2 ASM 9.x jars")
    ap.add_argument("--mekanism-jar", type=pathlib.Path, help="Path to Mekanism-Suite-26.4.jar")
    ap.add_argument("--ironfurnaces-jar", type=pathlib.Path, help="Path to ironfurnaces-neoforge-26.4-4.4.2.jar")
    ap.add_argument("--ars-jar", type=pathlib.Path, help="Path to ArsNouveau-Suite-26.4.jar")
    ap.add_argument("--eternalstarlight-jar", type=pathlib.Path, help="Path to eternalstarlight-26.4.jar")
    ap.add_argument("--create-jar", type=pathlib.Path, help="Path to Create-Suite-26.4.jar")
    ap.add_argument("--jei-jar", type=pathlib.Path, help="Path to JEI-Suite-26.4.jar")
    ap.add_argument("--ie-jar", type=pathlib.Path, help="Path to ImmersiveEngineering-Suite-26.4.jar")
    ap.add_argument("--aquaculture-jar", type=pathlib.Path, help="Path to Aquaculture-26.4-2.10.2.jar")
    ap.add_argument("--alexsmobs-jar", type=pathlib.Path, help="Path to AlexsMobs-Suite-26.4.jar")
    ap.add_argument("--check", action="store_true", help="Check only (exit 0=patched, 1=needs patch, 2=precondition mismatch)")
    args = ap.parse_args()

    targets = [
        ("mekanism", args.mekanism_jar, MEKANISM_CLASSES),
        ("ironfurnaces", args.ironfurnaces_jar, IRONFURNACES_CLASSES),
        ("ars", args.ars_jar, ARS_CLASSES),
        ("eternalstarlight", args.eternalstarlight_jar, ETERNALSTARLIGHT_CLASSES),
        ("create", args.create_jar, CREATE_CLASSES),
        ("jei", args.jei_jar, JEI_CLASSES),
        ("ie", args.ie_jar, IE_CLASSES),
        ("aquaculture", args.aquaculture_jar, AQUACULTURE_CLASSES),
        ("alexsmobs", args.alexsmobs_jar, ALEXSMOBS_CLASSES),
    ]
    active = [(n, p, c) for (n, p, c) in targets if p is not None]
    if not active:
        print("No target JARs specified.", file=sys.stderr)
        return 2

    overall_rc = 0
    with tempfile.TemporaryDirectory(prefix="v21_eb_fixes_") as td:
        tmp_dir = pathlib.Path(td)
        javac, java_exe = find_java_tools()
        asm_cp = collect_asm_cp(args.asm_dir)
        compile_java_patcher(tmp_dir, asm_cp, javac)
        cp = f"{tmp_dir}{os.pathsep}{asm_cp}"

        for name, jar_path, entries in active:
            if not jar_path.is_file():
                print(f"[PRECOND_FAIL] missing JAR: {jar_path}", file=sys.stderr)
                return 2
            rc = run_class_target(name, jar_path, entries, args.check, java_exe, cp, tmp_dir)
            if rc == 2:
                return 2
            if rc == 1:
                overall_rc = 1

    return overall_rc


if __name__ == "__main__":
    raise SystemExit(main())
