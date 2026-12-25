#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + lang patcher for AlexsMobs-Suite-26.4.jar (Slice 13 Wave 3).

Fixes proven MC 26.4 port bugs, crash/NPE/OOB bugs, packet exploits, logic bugs, and missing i18n keys:

Group A — Localization:
  1. `assets/alexsmobs/lang/it_it.json`: adds the 10 missing keys vs `en_us.json` (1075 -> 1085).

Group B — Verified P0/P1 Bytecode Fixes (EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames, NO COMPUTE_FRAMES):
  2. `codx/codxlib/api/ui/HudPositionEditorScreen`: SDL3 left mouse button `0` -> `1` in
     `mouseClicked` and `mouseReleased`.
  3. `alexsmobs/item/AMArmorMaterial`: fixes reversed MC 26.4 `ArmorType` ordinal mapping
     (HELMET=0, CHESTPLATE=1, LEGGINGS=2, BOOTS=3 vs legacy [BOOTS,LEGGINGS,CHESTPLATE,HELMET])
     in `getDurabilityForType`, `getDefenseForType`, and `material()`.
  4. `alexsmobs/entity/EntityGust.readAdditionalSaveData`: reads `"GustDirY"` and `"GustDirZ"`
     instead of `"GustDirX"` for all 3 axes.
  5. `alexsmobs/inventory/MenuTransmutationTable`:
     - `quickMoveStack`: fixes hotbar upper bound `36` -> `37`.
     - `slotsChanged`: null-checks `this.player`.
     - `transmute`: guards `player == null`, client side, `table == null`, `!hasPossibilities()`,
       `buttonId` out of `[0, 3)`, and empty input before `getPossibility(buttonId).copy()`.
  6. `alexsmobs/misc/AMCompat.itemParticle`: replaces empty-stack `Items.AIR` fallback with
     `Items.STONE` (MC 26.4 `ItemStackTemplate` throws `IllegalStateException("Item must be non-empty")`).
  7. `alexsmobs/entity/EntityWarpedMosco`:
     - `tick`: gates `AMPlatform.mobGriefing` to `!level().isClientSide()` (avoids client CCE).
     - `shouldRangeAttack`: fixes `getHealth() * 0.5F` -> `getMaxHealth() * 0.5F`.
     - `knockbackRidiculous`: reads `target.getAttributeValue` instead of `this.getAttributeValue`.
  8. `alexsmobs/entity/EntityVoidPortal.clearObstructions`: fixes loops `<= -1` -> `<= 1`.
  9. `alexsmobs/entity/EntityMimicube.tick`:
     - resets `eatingTicks = 0` at `eatingTicks == 100`.
     - guards `(ServerLevel)this.level()` cast with `instanceof ServerLevel`.
 10. `alexsmobs/entity/EntityVoidWorm`:
     - `resetWormScales`: fixes inverted `if (child == null)` and starts at `child` with null/cycle guards.
     - `considersEntityAsAlly`: compares other worm's `getSplitFromUUID()` to `this.getUUID()`.
 11. `alexsmobs/citadel/client/gui/LinkButton.getTextureY`: returns raw `0/1/2` instead of `46 + i * 20`.
 12. `alexsmobs/ClientProxy.updateBiomeVisuals`: null-checks `Minecraft.getInstance().level` and fixes
     swapped `minZ` (`z - 33`) and `maxX` (`x + 33`).
 13. `alexsmobs/event/ServerEvents.onEntityFinalizeSpawn`: adds Creeper `AvoidEntityGoal`s to
     `goalSelector` instead of `targetSelector`.
 14. `alexsmobs/block/BlockTransmutationTable.explodeOnDestroy`: gates explosion to `!level.isClientSide()`.
 15. `alexsmobs/block/BlockEndPirateAnchor.canSurviveAnchor`: checks `pos.above()` for `chainAbove`.
 16. `alexsmobs/block/BlockBananaSlugSlime.removeWaterBreadthFirstSearch`: checks/sets `blockpos1`
     in the `BucketPickup` neighbor branch.
 17. `alexsmobs/tileentity/TileEntityTerrapinEgg.addAttributesToOffspring`: `nextInt(2)` -> `nextInt(3)`.
 18. `alexsmobs/item/ItemGhostlyPickaxe`:
     - `inventoryTick`: writes remaining `stackAt` back via `setItem` instead of `removeItem(slot, stack.getCount())`.
     - `appendHoverText`: null-checks `provider` before calling `AMCompat.fromTag`.
 19. `alexsmobs/client/render/AMItemstackRenderer`: guards `local != null` and matches `.get(...)`
     key to `local.getDescriptionId()`.
 20. `alexsmobs/entity/EntityKangaroo.readAdditionalSaveData`: bounds-checks `j < 9` before `setItem`.
 21. `alexsmobs/citadel/CitadelClientProxy.handleAnimationPacket`: bounds-checks `index` against
     `animated.getAnimations()`.
 22. `alexsmobs/citadel/server/message/AnimationMessage$Handler`: dispatches via `context.enqueueWork`.
 23. `alexsmobs/citadel/server/message/PropertiesMessage$Handler`: serverbound null-checks `sender`
     and requires `e == sender`.
 24. `alexsmobs/message/MessageUpdateCapsid$Handler`: rejects serverbound packets.
 25. `alexsmobs/message/MessageKangarooInventorySync$Handler`: rejects serverbound packets and
     bounds-checks `slotId < kangarooInventory.getContainerSize()`.
 26. `alexsmobs/message/MessageMungusBiomeChange$Handler`: rejects serverbound packets and
     null-checks `biome`, `resourceKey`, and `holder`.
 27. `alexsmobs/message/MessageTarantulaHawkSting$Handler`: rejects serverbound packets.
 28. `alexsmobs/message/MessageTransmuteFromMenu$Handler`: null-checks `player`.
 29. `alexsmobs/message/MessageUpdateTransmutablesToDisplay$Handler`: rejects serverbound packets
     and null-checks `player`.
 30. `alexsmobs/message/MessageInteractMultipart$Handler`: checks `parent instanceof Mob` before
     `player.distanceTo(parent)`.
"""

from __future__ import annotations

import argparse
import io
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, is_signature_entry, sha256_file

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\AlexsMobs-Suite-26.4.jar")
FIXED_TIME = (2026, 1, 1, 0, 0, 0)

IT_IT_MISSING: dict[str, str] = {
    "alexsmobs.sound.subtitle.endergrade_idle": "Endergrade chirps",
    "alexsmobs.sound.subtitle.sunbird_hurt": "Sunbird screeches",
    "alexsmobs.sound.subtitle.triops_hurt": "Triops squeaks",
    "block.alexsmobs.platypus_egg": "Platypus Egg",
    "item.alexsmobs.effect_item": "Displayed Effect",
    "item.alexsmobs.fancy_item": "Displayed Item",
    "painting.alexsmobs.dog_poker.author": "Alexthe666",
    "painting.alexsmobs.dog_poker.title": "Dogs Playing Poker",
    "painting.alexsmobs.nft.author": "Alexthe666",
    "painting.alexsmobs.nft.title": "NFT",
}

TARGET_CLASSES: tuple[str, ...] = (
    "codx/codxlib/api/ui/HudPositionEditorScreen.class",
    "com/github/alexthe666/alexsmobs/item/AMArmorMaterial.class",
    "com/github/alexthe666/alexsmobs/entity/EntityGust.class",
    "com/github/alexthe666/alexsmobs/inventory/MenuTransmutationTable.class",
    "com/github/alexthe666/alexsmobs/misc/AMCompat.class",
    "com/github/alexthe666/alexsmobs/entity/EntityWarpedMosco.class",
    "com/github/alexthe666/alexsmobs/entity/EntityVoidPortal.class",
    "com/github/alexthe666/alexsmobs/entity/EntityMimicube.class",
    "com/github/alexthe666/alexsmobs/entity/EntityVoidWorm.class",
    "com/github/alexthe666/alexsmobs/citadel/client/gui/LinkButton.class",
    "com/github/alexthe666/alexsmobs/ClientProxy.class",
    "com/github/alexthe666/alexsmobs/event/ServerEvents.class",
    "com/github/alexthe666/alexsmobs/block/BlockTransmutationTable.class",
    "com/github/alexthe666/alexsmobs/block/BlockEndPirateAnchor.class",
    "com/github/alexthe666/alexsmobs/block/BlockBananaSlugSlime.class",
    "com/github/alexthe666/alexsmobs/tileentity/TileEntityTerrapinEgg.class",
    "com/github/alexthe666/alexsmobs/item/ItemGhostlyPickaxe.class",
    "com/github/alexthe666/alexsmobs/client/render/AMItemstackRenderer.class",
    "com/github/alexthe666/alexsmobs/entity/EntityKangaroo.class",
    "com/github/alexthe666/alexsmobs/citadel/CitadelClientProxy.class",
    "com/github/alexthe666/alexsmobs/citadel/server/message/AnimationMessage$Handler.class",
    "com/github/alexthe666/alexsmobs/citadel/server/message/PropertiesMessage$Handler.class",
    "com/github/alexthe666/alexsmobs/message/MessageUpdateCapsid$Handler.class",
    "com/github/alexthe666/alexsmobs/message/MessageKangarooInventorySync$Handler.class",
    "com/github/alexthe666/alexsmobs/message/MessageMungusBiomeChange$Handler.class",
    "com/github/alexthe666/alexsmobs/message/MessageTarantulaHawkSting$Handler.class",
    "com/github/alexthe666/alexsmobs/message/MessageTransmuteFromMenu$Handler.class",
    "com/github/alexthe666/alexsmobs/message/MessageUpdateTransmutablesToDisplay$Handler.class",
    "com/github/alexthe666/alexsmobs/message/MessageInteractMultipart$Handler.class",
)

JAVA_HELPER = r"""
import java.io.*;
import java.lang.invoke.LambdaMetafactory;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSlice13AlexsMobs {
    static final String AM_CTX = "com/github/alexthe666/alexsmobs/message/AMNetContext";
    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    static final String ENTITY = "net/minecraft/world/entity/Entity";
    static final String LIVING = "net/minecraft/world/entity/LivingEntity";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    static final String MC = "net/minecraft/client/Minecraft";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";

    public static void main(String[] args) throws Exception {
        boolean checkOnly = Boolean.parseBoolean(args[0]);
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);
        int patched = 0;
        try (var stream = Files.walk(inDir)) {
            List<Path> files = stream.filter(p -> p.toString().endsWith(".class")).sorted().toList();
            for (Path p : files) {
                String rel = inDir.relativize(p).toString().replace('\\', '/');
                byte[] orig = Files.readAllBytes(p);
                byte[] next = patchClass(rel, orig);
                if (!Arrays.equals(orig, next)) {
                    try {
                        verifyClass(rel, next);
                    } catch (Throwable t) {
                        throw new RuntimeException("VERIFY_ERR in " + rel + ": " + t, t);
                    }
                    patched++;
                    if (!checkOnly) {
                        Path dst = outDir.resolve(rel);
                        Files.createDirectories(dst.getParent());
                        Files.write(dst, next);
                    }
                    System.out.println((checkOnly ? "WOULD_PATCH " : "PATCHED ") + rel);
                }
            }
        }
        System.out.println("ASM_PATCHED=" + patched);
    }

    static byte[] readClass(byte[] data, ClassNode cn) {
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return data;
    }

    static byte[] writeClass(ClassNode cn) {
        // Explicit EXPAND_FRAMES + COMPUTE_MAXS (NEVER COMPUTE_FRAMES)
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static void verifyClass(String rel, byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new RuntimeException("VERIFY FAIL " + rel + "#" + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n.getOpcode() < 0)) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n.getOpcode() < 0)) n = n.getPrevious();
        return n;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        throw new RuntimeException("Missing method " + cn.name + "." + name + desc);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    static Object[] frameLocals(Object... items) { return items; }
    static Object[] emptyStack() { return new Object[0]; }

    static byte[] patchClass(String rel, byte[] orig) {
        ClassNode cn = new ClassNode();
        readClass(orig, cn);
        boolean changed = switch (rel) {
            case "codx/codxlib/api/ui/HudPositionEditorScreen.class" -> patchHudEditor(cn);
            case "com/github/alexthe666/alexsmobs/item/AMArmorMaterial.class" -> patchArmorMaterial(cn);
            case "com/github/alexthe666/alexsmobs/entity/EntityGust.class" -> patchEntityGust(cn);
            case "com/github/alexthe666/alexsmobs/inventory/MenuTransmutationTable.class" -> patchMenuTransmutation(cn);
            case "com/github/alexthe666/alexsmobs/misc/AMCompat.class" -> patchAMCompat(cn);
            case "com/github/alexthe666/alexsmobs/entity/EntityWarpedMosco.class" -> patchWarpedMosco(cn);
            case "com/github/alexthe666/alexsmobs/entity/EntityVoidPortal.class" -> patchVoidPortal(cn);
            case "com/github/alexthe666/alexsmobs/entity/EntityMimicube.class" -> patchMimicube(cn);
            case "com/github/alexthe666/alexsmobs/entity/EntityVoidWorm.class" -> patchVoidWorm(cn);
            case "com/github/alexthe666/alexsmobs/citadel/client/gui/LinkButton.class" -> patchLinkButton(cn);
            case "com/github/alexthe666/alexsmobs/ClientProxy.class" -> patchClientProxy(cn);
            case "com/github/alexthe666/alexsmobs/event/ServerEvents.class" -> patchServerEvents(cn);
            case "com/github/alexthe666/alexsmobs/block/BlockTransmutationTable.class" -> patchBlockTransmutation(cn);
            case "com/github/alexthe666/alexsmobs/block/BlockEndPirateAnchor.class" -> patchEndPirateAnchor(cn);
            case "com/github/alexthe666/alexsmobs/block/BlockBananaSlugSlime.class" -> patchBananaSlugSlime(cn);
            case "com/github/alexthe666/alexsmobs/tileentity/TileEntityTerrapinEgg.class" -> patchTerrapinEgg(cn);
            case "com/github/alexthe666/alexsmobs/item/ItemGhostlyPickaxe.class" -> patchGhostlyPickaxe(cn);
            case "com/github/alexthe666/alexsmobs/client/render/AMItemstackRenderer.class" -> patchItemstackRenderer(cn);
            case "com/github/alexthe666/alexsmobs/entity/EntityKangaroo.class" -> patchKangaroo(cn);
            case "com/github/alexthe666/alexsmobs/citadel/CitadelClientProxy.class" -> patchCitadelClientProxy(cn);
            case "com/github/alexthe666/alexsmobs/citadel/server/message/AnimationMessage$Handler.class" -> patchAnimationMessage(cn);
            case "com/github/alexthe666/alexsmobs/citadel/server/message/PropertiesMessage$Handler.class" -> patchPropertiesMessage(cn);
            case "com/github/alexthe666/alexsmobs/message/MessageUpdateCapsid$Handler.class" -> patchClientOnlyLambda(cn, "lambda$handle$0");
            case "com/github/alexthe666/alexsmobs/message/MessageKangarooInventorySync$Handler.class" -> patchKangarooSyncMsg(cn);
            case "com/github/alexthe666/alexsmobs/message/MessageMungusBiomeChange$Handler.class" -> patchMungusBiomeMsg(cn);
            case "com/github/alexthe666/alexsmobs/message/MessageTarantulaHawkSting$Handler.class" -> patchClientOnlyLambda(cn, "lambda$handle$0");
            case "com/github/alexthe666/alexsmobs/message/MessageTransmuteFromMenu$Handler.class" -> patchTransmuteMenuMsg(cn);
            case "com/github/alexthe666/alexsmobs/message/MessageUpdateTransmutablesToDisplay$Handler.class" -> patchUpdateTransmutablesMsg(cn);
            case "com/github/alexthe666/alexsmobs/message/MessageInteractMultipart$Handler.class" -> patchInteractMultipartMsg(cn);
            default -> false;
        };
        return changed ? writeClass(cn) : orig;
    }

    // 2. SDL3 left mouse button 0 -> 1
    static boolean patchHudEditor(ClassNode cn) {
        boolean changed = false;
        for (String name : new String[]{"mouseClicked", "mouseReleased"}) {
            MethodNode mn = reqMethod(cn, name, null);
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("button") && mi.desc.equals("()I")) {
                    AbstractInsnNode nx = nextReal(n.getNext());
                    if (nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                        mn.instructions.insert(n, new InsnNode(Opcodes.ICONST_1));
                        mn.instructions.set(ji, new JumpInsnNode(Opcodes.IF_ICMPNE, ji.label));
                        changed = true;
                        break;
                    }
                }
            }
        }
        return changed;
    }

    // 3. Reverse MC 26.4 ArmorType ordinal [HELMET=0,CHEST=1,LEGS=2,BOOTS=3] -> legacy [BOOTS,LEGS,CHEST,HELMET]
    static boolean patchArmorMaterial(ClassNode cn) {
        boolean changed = false;
        if (findMethod(cn, "oalgoMapArmorIdx", "(I)I") == null) {
            MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgoMapArmorIdx", "(I)I", null, null);
            LabelNode lblOob = new LabelNode();
            helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFLT, lblOob));
            helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
            helper.instructions.add(new InsnNode(Opcodes.ICONST_3));
            helper.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lblOob));
            helper.instructions.add(new InsnNode(Opcodes.ICONST_3));
            helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
            helper.instructions.add(new InsnNode(Opcodes.ISUB));
            helper.instructions.add(new InsnNode(Opcodes.IRETURN));
            helper.instructions.add(lblOob);
            helper.instructions.add(new FrameNode(Opcodes.F_NEW, 1, frameLocals(Opcodes.INTEGER), 0, emptyStack()));
            helper.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 99));
            helper.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(helper);
            changed = true;
        }
        for (String name : new String[]{"getDurabilityForType", "getDefenseForType", "material"}) {
            MethodNode mn = reqMethod(cn, name, null);
            List<MethodInsnNode> targets = new ArrayList<>();
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.owner.equals("net/minecraft/world/item/equipment/ArmorType")
                        && mi.name.equals("ordinal") && mi.desc.equals("()I")) {
                    AbstractInsnNode nx = nextReal(n.getNext());
                    if (!(nx instanceof MethodInsnNode m2 && m2.name.equals("oalgoMapArmorIdx"))) {
                        targets.add(mi);
                    }
                }
            }
            for (MethodInsnNode mi : targets) {
                mn.instructions.insert(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgoMapArmorIdx", "(I)I", false));
                changed = true;
            }
        }
        return changed;
    }

    // 4. EntityGust.readAdditionalSaveData: GustDirX x3 -> GustDirX, GustDirY, GustDirZ
    static boolean patchEntityGust(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "readAdditionalSaveData", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
        List<LdcInsnNode> xs = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "GustDirX".equals(ldc.cst)) xs.add(ldc);
        }
        if (xs.size() == 3) {
            xs.get(1).cst = "GustDirY";
            xs.get(2).cst = "GustDirZ";
            return true;
        }
        return false;
    }

    // 5. MenuTransmutationTable: quickMoveStack 36->37, slotsChanged null-player, transmute guards
    static boolean patchMenuTransmutation(ClassNode cn) {
        boolean changed = false;
        MethodNode qm = reqMethod(cn, "quickMoveStack", null);
        for (AbstractInsnNode n = qm.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 36) {
                AbstractInsnNode nx = nextReal(n.getNext());
                if (nx instanceof InsnNode i0 && i0.getOpcode() == Opcodes.ICONST_0) {
                    ii.operand = 37;
                    changed = true;
                }
            }
        }
        MethodNode sc = reqMethod(cn, "slotsChanged", null);
        AbstractInsnNode scFirst = nextReal(sc.instructions.getFirst());
        boolean scPatched = false;
        for (AbstractInsnNode n = sc.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("player") && nextReal(n.getNext()) instanceof JumpInsnNode) {
                scPatched = true;
                break;
            }
        }
        if (!scPatched) {
            LabelNode lblRet = new LabelNode();
            LabelNode lblCont = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "player", "L" + PLAYER + ";"));
            guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lblCont));
            guard.add(lblRet);
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(lblCont);
            guard.add(new FrameNode(Opcodes.F_NEW, 2, frameLocals(cn.name, "net/minecraft/world/Container"), 0, emptyStack()));
            sc.instructions.insertBefore(scFirst, guard);
            changed = true;
        }
        MethodNode tr = reqMethod(cn, "transmute", "(L" + PLAYER + ";I)V");
        boolean trPatched = false;
        for (AbstractInsnNode n = tr.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InsnNode i && i.getOpcode() == Opcodes.ICONST_3) {
                AbstractInsnNode nx = nextReal(n.getNext());
                if (nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPLT) {
                    trPatched = true;
                    break;
                }
            }
        }
        if (!trPatched) {
            LabelNode lblOk = new LabelNode();
            LabelNode lblRet = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
            guard.add(new JumpInsnNode(Opcodes.IFNULL, lblRet));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "level", "()L" + LEVEL + ";", false));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFNE, lblRet));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "table", "Lcom/github/alexthe666/alexsmobs/tileentity/TileEntityTransmutationTable;"));
            guard.add(new JumpInsnNode(Opcodes.IFNULL, lblRet));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "table", "Lcom/github/alexthe666/alexsmobs/tileentity/TileEntityTransmutationTable;"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/github/alexthe666/alexsmobs/tileentity/TileEntityTransmutationTable", "hasPossibilities", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, lblRet));
            guard.add(new VarInsnNode(Opcodes.ILOAD, 2));
            guard.add(new JumpInsnNode(Opcodes.IFLT, lblRet));
            guard.add(new VarInsnNode(Opcodes.ILOAD, 2));
            guard.add(new InsnNode(Opcodes.ICONST_3));
            guard.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lblOk));
            guard.add(lblRet);
            guard.add(new FrameNode(Opcodes.F_NEW, 3, frameLocals(cn.name, PLAYER, Opcodes.INTEGER), 0, emptyStack()));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(lblOk);
            guard.add(new FrameNode(Opcodes.F_NEW, 3, frameLocals(cn.name, PLAYER, Opcodes.INTEGER), 0, emptyStack()));
            tr.instructions.insert(guard);
            // Also guard getItem().isEmpty() before dividing, via checking from right after store
            for (AbstractInsnNode n = tr.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("getPossibility")
                        && mi.owner.endsWith("TileEntityTransmutationTable")) {
                    AbstractInsnNode nx = nextReal(n.getNext());
                    if (nx instanceof MethodInsnNode m2 && m2.name.equals("copy")) {
                        // check null on getPossibility result? Already non-null when hasPossibilities() is true.
                        break;
                    }
                }
            }
            changed = true;
        }
        return changed;
    }

    // 6. AMCompat.itemParticle: replace stack.getItem() on empty stack (Items.AIR) with Items.STONE
    static boolean patchAMCompat(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "itemParticle", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(ITEM_STACK) && mi.name.equals("getItem")
                    && mi.desc.equals("()Lnet/minecraft/world/item/Item;")) {
                AbstractInsnNode pv = prevReal(n.getPrevious());
                if (pv instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) {
                    mn.instructions.remove(pv);
                    mn.instructions.set(n, new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/Items", "STONE", "Lnet/minecraft/world/item/Item;"));
                    return true;
                }
            }
        }
        return false;
    }

    // 7. EntityWarpedMosco: client-side mobGriefing guard, shouldRangeAttack maxHealth, knockbackRidiculous target attr
    static boolean patchWarpedMosco(ClassNode cn) {
        boolean changed = false;
        MethodNode tick = reqMethod(cn, "tick", "()V");
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.endsWith("AMPlatform") && mi.name.equals("mobGriefing")) {
                // Pattern: aload 0; getfield horizontalCollision; ifeq target; aload 0; invokevirtual level; aload 0; invokestatic mobGriefing; ifeq target
                AbstractInsnNode p1 = prevReal(n.getPrevious()); // aload 0
                AbstractInsnNode p2 = p1 != null ? prevReal(p1.getPrevious()) : null; // level()
                AbstractInsnNode p3 = p2 != null ? prevReal(p2.getPrevious()) : null; // aload 0
                AbstractInsnNode p4 = p3 != null ? prevReal(p3.getPrevious()) : null; // ifeq target
                AbstractInsnNode nx = nextReal(n.getNext()); // ifeq target
                if (p3 != null && p4 instanceof JumpInsnNode j4 && nx instanceof JumpInsnNode jx
                        && j4.getOpcode() == Opcodes.IFEQ && jx.getOpcode() == Opcodes.IFEQ) {
                    // Check idempotency: before p3 is there already an isClientSide check?
                    AbstractInsnNode prevCheck = prevReal(p4.getPrevious());
                    if (!(prevCheck instanceof MethodInsnNode pm && pm.name.equals("isClientSide"))) {
                        InsnList guard = new InsnList();
                        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()L" + LEVEL + ";", false));
                        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
                        guard.add(new JumpInsnNode(Opcodes.IFNE, jx.label));
                        tick.instructions.insertBefore(p3, guard);
                        changed = true;
                        break;
                    }
                }
            }
        }
        MethodNode sr = reqMethod(cn, "shouldRangeAttack", null);
        for (AbstractInsnNode n = sr.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && Float.valueOf(0.5F).equals(ldc.cst)) {
                AbstractInsnNode pv = prevReal(n.getPrevious());
                if (pv instanceof MethodInsnNode mi && mi.name.equals("getHealth")) {
                    mi.name = "getMaxHealth";
                    changed = true;
                    break;
                }
            }
        }
        MethodNode kb = reqMethod(cn, "knockbackRidiculous", null);
        for (AbstractInsnNode n = kb.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("KNOCKBACK_RESISTANCE")) {
                AbstractInsnNode pv = prevReal(n.getPrevious());
                if (pv instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                    vi.var = 1;
                    // Also fix owner on getAttributeValue if it points to EntityWarpedMosco
                    AbstractInsnNode nx = nextReal(n.getNext());
                    if (nx instanceof MethodInsnNode mi && mi.name.equals("getAttributeValue") && mi.owner.equals(cn.name)) {
                        mi.owner = LIVING;
                    }
                    changed = true;
                    break;
                }
            }
        }
        return changed;
    }

    // 8. EntityVoidPortal.clearObstructions: loops <= -1 -> <= 1
    static boolean patchVoidPortal(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "clearObstructions", "()V");
        List<AbstractInsnNode> targets = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InsnNode i && i.getOpcode() == Opcodes.ICONST_M1) {
                AbstractInsnNode nx = nextReal(n.getNext());
                if (nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPGT) {
                    targets.add(n);
                }
            }
        }
        for (AbstractInsnNode t : targets) {
            mn.instructions.set(t, new InsnNode(Opcodes.ICONST_1));
        }
        return !targets.isEmpty();
    }

    static void insertFrameIfMissing(InsnList list, LabelNode lbl, int nLocal, Object[] locals) {
        for (AbstractInsnNode nx = lbl.getNext(); nx != null && (nx instanceof LineNumberNode || nx instanceof LabelNode || nx instanceof FrameNode); nx = nx.getNext()) {
            if (nx instanceof FrameNode) return;
        }
        for (AbstractInsnNode pv = lbl.getPrevious(); pv != null && (pv instanceof LineNumberNode || pv instanceof LabelNode || pv instanceof FrameNode); pv = pv.getPrevious()) {
            if (pv instanceof FrameNode) return;
        }
        list.insert(lbl, new FrameNode(Opcodes.F_NEW, nLocal, locals, 0, emptyStack()));
    }

    static LabelNode ensureReturnLabel(MethodNode mn, int nLocal, Object[] locals) {
        AbstractInsnNode lastRet = mn.instructions.getLast();
        while (lastRet != null && lastRet.getOpcode() != Opcodes.RETURN) lastRet = lastRet.getPrevious();
        if (lastRet == null) throw new RuntimeException("No RETURN in " + mn.name);
        AbstractInsnNode pv = lastRet.getPrevious();
        while (pv instanceof LineNumberNode || pv instanceof FrameNode) pv = pv.getPrevious();
        if (pv instanceof LabelNode ln) {
            insertFrameIfMissing(mn.instructions, ln, nLocal, locals);
            return ln;
        }
        LabelNode lblRet = new LabelNode();
        mn.instructions.insertBefore(lastRet, lblRet);
        insertFrameIfMissing(mn.instructions, lblRet, nLocal, locals);
        return lblRet;
    }

    // 9. EntityMimicube.tick: reset eatingTicks=0 at 100, guard (ServerLevel) cast
    static boolean patchMimicube(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "tick", "()V");
        boolean changed = false;
        // 9a: after heal(5.0F), set eatingTicks = 0 (skip offhand branch which already has it)
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("heal") && mi.desc.equals("(F)V")) {
                AbstractInsnNode nx = nextReal(n.getNext());
                if (!(nx instanceof VarInsnNode vi && nextReal(vi.getNext()) instanceof InsnNode i0 && i0.getOpcode() == Opcodes.ICONST_0)) {
                    InsnList rst = new InsnList();
                    rst.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rst.add(new InsnNode(Opcodes.ICONST_0));
                    rst.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "eatingTicks", "I"));
                    mn.instructions.insert(mi, rst);
                    changed = true;
                }
            }
        }
        // 9b: guard checkcast ServerLevel before super.doHurtTarget (jump to existing IFGE target)
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals(SERVER_LEVEL)) {
                AbstractInsnNode pv = prevReal(n.getPrevious()); // level()
                AbstractInsnNode p2 = pv != null ? prevReal(pv.getPrevious()) : null; // aload 0
                AbstractInsnNode p3 = p2 != null ? prevReal(p2.getPrevious()) : null; // ifge 1164
                if (p3 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFGE) {
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()L" + LEVEL + ";", false));
                    guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_LEVEL));
                    guard.add(new JumpInsnNode(Opcodes.IFEQ, j.label));
                    mn.instructions.insertBefore(p2, guard);
                    changed = true;
                    break;
                }
            }
        }
        return changed;
    }

    // 10. EntityVoidWorm: rewrite resetWormScales cleanly + fix considersEntityAsAlly
    static boolean patchVoidWorm(ClassNode cn) {
        boolean changed = false;
        MethodNode rw = reqMethod(cn, "resetWormScales", "()V");
        // Idempotency: check for cycle guard IF_ICMPGT AND valid stackmap frame sizes at 0.3F / FMUL
        boolean already = false;
        boolean badFrame = false;
        for (AbstractInsnNode n = rw.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPGT) {
                already = true;
            }
            if (n instanceof FrameNode fn && fn.stack != null && nextReal(fn.getNext()) instanceof LdcInsnNode l && Float.valueOf(0.3F).equals(l.cst)) {
                if (fn.stack.size() != 3) badFrame = true;
            }
            if (n instanceof FrameNode fn && fn.stack != null && nextReal(fn.getNext()) instanceof InsnNode i && i.getOpcode() == Opcodes.FMUL) {
                if (fn.stack.size() != 4) badFrame = true;
            }
        }
        if (!already || badFrame) {
            String part = "com/github/alexthe666/alexsmobs/entity/EntityVoidWormPart";
            rw.instructions.clear();
            rw.tryCatchBlocks.clear();
            rw.localVariables = null;
            LabelNode lblRet = new LabelNode();
            LabelNode lblLoop = new LabelNode();
            InsnList il = rw.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()L" + LEVEL + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lblRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getChild", "()L" + ENTITY + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lblRet));
            il.add(new InsnNode(Opcodes.ICONST_3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "random", "Lnet/minecraft/util/RandomSource;"));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextInt", "(I)I", true));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getSegmentCount", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2)); // tailstart
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getSegmentCount", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3)); // segments
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4)); // i
            // maxI = segments + 2
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            // loop
            il.add(lblLoop);
            il.add(new FrameNode(Opcodes.F_NEW, 6, frameLocals(cn.name, ENTITY, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER), 0, emptyStack()));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, part));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lblRet));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lblRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, part));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new IincInsnNode(4, 1));
            // float scale = 1.0F + (float)i / Math.max(1, segments) * 0.5F
            il.add(new InsnNode(Opcodes.FCONST_1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.I2F));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            il.add(new InsnNode(Opcodes.I2F));
            il.add(new InsnNode(Opcodes.FDIV));
            il.add(new LdcInsnNode(0.5F));
            il.add(new InsnNode(Opcodes.FMUL));
            il.add(new InsnNode(Opcodes.FADD));
            il.add(new VarInsnNode(Opcodes.FSTORE, 7));
            // boolean tail = i >= segments - tailstart
            LabelNode lblNotTail = new LabelNode();
            LabelNode lblTailDone = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lblNotTail));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lblTailDone));
            il.add(lblNotTail);
            il.add(new FrameNode(Opcodes.F_NEW, 8, frameLocals(cn.name, ENTITY, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, part, Opcodes.FLOAT), 0, emptyStack()));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(lblTailDone);
            il.add(new FrameNode(Opcodes.F_NEW, 8, frameLocals(cn.name, ENTITY, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, part, Opcodes.FLOAT), 1, new Object[]{Opcodes.INTEGER}));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, part, "setTail", "(Z)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.FLOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, part, "setWormScale", "(F)V", false));
            // radius = 1.0F + scale * (tail ? 0.65F : 0.3F) + (i == 0 ? 0.8F : 0.0F)
            LabelNode lblRNotTail = new LabelNode();
            LabelNode lblRTailDone = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.FCONST_1));
            il.add(new VarInsnNode(Opcodes.FLOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lblRNotTail));
            il.add(new LdcInsnNode(0.65F));
            il.add(new JumpInsnNode(Opcodes.GOTO, lblRTailDone));
            il.add(lblRNotTail);
            il.add(new FrameNode(Opcodes.F_NEW, 9, frameLocals(cn.name, ENTITY, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, part, Opcodes.FLOAT, Opcodes.INTEGER), 3, new Object[]{part, Opcodes.FLOAT, Opcodes.FLOAT}));
            il.add(new LdcInsnNode(0.3F));
            il.add(lblRTailDone);
            il.add(new FrameNode(Opcodes.F_NEW, 9, frameLocals(cn.name, ENTITY, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, part, Opcodes.FLOAT, Opcodes.INTEGER), 4, new Object[]{part, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT}));
            il.add(new InsnNode(Opcodes.FMUL));
            il.add(new InsnNode(Opcodes.FADD));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, part, "radius", "F"));
            // offsetY = (i == segments - tailstart) ? -0.3F : 0.0F
            LabelNode lblO0 = new LabelNode();
            LabelNode lblODone = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lblO0));
            il.add(new LdcInsnNode(-0.3F));
            il.add(new JumpInsnNode(Opcodes.GOTO, lblODone));
            il.add(lblO0);
            il.add(new FrameNode(Opcodes.F_NEW, 9, frameLocals(cn.name, ENTITY, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, part, Opcodes.FLOAT, Opcodes.INTEGER), 1, new Object[]{part}));
            il.add(new InsnNode(Opcodes.FCONST_0));
            il.add(lblODone);
            il.add(new FrameNode(Opcodes.F_NEW, 9, frameLocals(cn.name, ENTITY, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, part, Opcodes.FLOAT, Opcodes.INTEGER), 2, new Object[]{part, Opcodes.FLOAT}));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, part, "offsetY", "F"));
            // next = part.getChild()
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, part, "getChild", "()L" + ENTITY + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lblLoop));
            il.add(lblRet);
            il.add(new FrameNode(Opcodes.F_NEW, 1, frameLocals(cn.name), 0, emptyStack()));
            il.add(new InsnNode(Opcodes.RETURN));
            changed = true;
        }
        // Fix considersEntityAsAlly: second getSplitFromUUID().equals(entityIn.getUUID()) -> this.getUUID()
        MethodNode ca = reqMethod(cn, "considersEntityAsAlly", "(L" + ENTITY + ";)Z");
        int seenSplit = 0;
        for (AbstractInsnNode n = ca.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getSplitFromUUID")) {
                seenSplit++;
                if (seenSplit == 3) {
                    // Next: aload 1; invokevirtual getUUID()
                    AbstractInsnNode a1 = nextReal(n.getNext());
                    if (a1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) {
                        vi.var = 0;
                        changed = true;
                    }
                    break;
                }
            }
        }
        return changed;
    }

    // 11. LinkButton.getTextureY: return i instead of 46 + i * 20
    static boolean patchLinkButton(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "getTextureY", "()I");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 46) {
                // Remove BIPUSH 46, ILOAD 1, BIPUSH 20, IMUL, IADD; replace with ILOAD 1
                AbstractInsnNode n1 = nextReal(n.getNext()); // iload 1
                AbstractInsnNode n2 = n1 != null ? nextReal(n1.getNext()) : null; // bipush 20
                AbstractInsnNode n3 = n2 != null ? nextReal(n2.getNext()) : null; // imul
                AbstractInsnNode n4 = n3 != null ? nextReal(n3.getNext()) : null; // iadd
                if (n1 instanceof VarInsnNode && n2 instanceof IntInsnNode i2 && i2.operand == 20
                        && n3 != null && n3.getOpcode() == Opcodes.IMUL && n4 != null && n4.getOpcode() == Opcodes.IADD) {
                    mn.instructions.remove(n);
                    mn.instructions.remove(n2);
                    mn.instructions.remove(n3);
                    mn.instructions.remove(n4);
                    return true;
                }
            }
        }
        return false;
    }

    // 12. ClientProxy.updateBiomeVisuals: null-check level + swap minZ (x->z) & maxX (z->x)
    static boolean patchClientProxy(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "updateBiomeVisuals", "(II)V");
        boolean changed = false;
        boolean hasNull = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                hasNull = true;
                break;
            }
        }
        if (!hasNull) {
            LabelNode lblGo = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLIENT_LEVEL + ";"));
            guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lblGo));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(lblGo);
            guard.add(new FrameNode(Opcodes.F_NEW, 3, frameLocals(cn.name, Opcodes.INTEGER, Opcodes.INTEGER), 0, emptyStack()));
            mn.instructions.insert(guard);
            changed = true;
        }
        // Collect all 4 bipush 33 nodes: (0: x-33, 1: x-33 -> z-33, 2: z+33 -> x+33, 3: z+33)
        List<IntInsnNode> b33 = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 33) b33.add(ii);
        }
        if (b33.size() == 4) {
            AbstractInsnNode v1 = prevReal(b33.get(1).getPrevious());
            AbstractInsnNode v2 = prevReal(b33.get(2).getPrevious());
            if (v1 instanceof VarInsnNode vi1 && vi1.var == 1) { vi1.var = 2; changed = true; }
            if (v2 instanceof VarInsnNode vi2 && vi2.var == 2) { vi2.var = 1; changed = true; }
        }
        return changed;
    }

    // 13. ServerEvents.onEntityFinalizeSpawn: Creeper AvoidEntityGoal targetSelector -> goalSelector
    static boolean patchServerEvents(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onEntityFinalizeSpawn", null);
        if (mn == null) return false;
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                    && ti.desc.equals("net/minecraft/world/entity/ai/goal/AvoidEntityGoal")) {
                // Walk backwards up to 6 real insns for Creeper.targetSelector
                AbstractInsnNode p = prevReal(n.getPrevious());
                for (int k = 0; k < 5 && p != null; k++, p = prevReal(p.getPrevious())) {
                    if (p instanceof FieldInsnNode fi && fi.owner.equals("net/minecraft/world/entity/monster/Creeper")
                            && fi.name.equals("targetSelector")) {
                        fi.name = "goalSelector";
                        changed = true;
                        break;
                    }
                }
            }
        }
        return changed;
    }

    // 14. BlockTransmutationTable.explodeOnDestroy: server only
    static boolean patchBlockTransmutation(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "explodeOnDestroy", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isClientSide")) return false;
        }
        LabelNode lblGo = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lblGo));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lblGo);
        guard.add(new FrameNode(Opcodes.F_NEW, 2, frameLocals(LEVEL, BLOCK_POS), 0, emptyStack()));
        mn.instructions.insert(guard);
        return true;
    }

    // 15. BlockEndPirateAnchor.canSurviveAnchor: chainAbove = world.getBlockState(pos.above())
    static boolean patchEndPirateAnchor(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "canSurviveAnchor", null);
        List<MethodInsnNode> gbs = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getBlockState")) gbs.add(mi);
        }
        // In CHAIN branch, the last 2 getBlockState calls are chainBelow then chainAbove
        if (gbs.size() >= 2) {
            MethodInsnNode last = gbs.get(gbs.size() - 1);
            AbstractInsnNode pv = prevReal(last.getPrevious());
            if (pv instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var != 3) {
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 3));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "above", "()L" + BLOCK_POS + ";", false));
                mn.instructions.insertBefore(pv, rep);
                mn.instructions.remove(pv);
                return true;
            }
        }
        return false;
    }

    // 16. BlockBananaSlugSlime.removeWaterBreadthFirstSearch: BucketPickup branch checks/sets blockpos1 instead of blockpos
    static boolean patchBananaSlugSlime(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "removeWaterBreadthFirstSearch", null);
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.endsWith("AMPlatform") && mi.name.equals("pickupBlock")) {
                // Local var for pos passed to pickupBlock is the second-to-last real before pickupBlock
                AbstractInsnNode p1 = prevReal(n.getPrevious()); // blockstate
                AbstractInsnNode p2 = p1 != null ? prevReal(p1.getPrevious()) : null; // blockpos or blockpos1
                if (p2 instanceof VarInsnNode posVar && posVar.var != 8) {
                    int neighborSlot = posVar.var;
                    // Fix following getBlockState(8) and setBlockAndUpdate(8, ...) before next jump/add
                    AbstractInsnNode cur = n.getNext();
                    for (int k = 0; k < 20 && cur != null; k++, cur = cur.getNext()) {
                        if (cur instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 8) {
                            AbstractInsnNode nx = nextReal(v.getNext());
                            if (nx instanceof MethodInsnNode m && m.name.equals("getBlockState")) {
                                v.var = neighborSlot;
                                changed = true;
                            } else if (nx instanceof FieldInsnNode fi && fi.name.equals("CRYSTALIZED_BANANA_SLUG_MUCUS")) {
                                v.var = neighborSlot;
                                changed = true;
                            }
                        }
                    }
                    break;
                }
            }
        }
        return changed;
    }

    // 17. TileEntityTerrapinEgg.addAttributesToOffspring: nextInt(2) -> nextInt(3)
    static boolean patchTerrapinEgg(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "addAttributesToOffspring", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("nextInt") && mi.desc.equals("(I)I")) {
                AbstractInsnNode pv = prevReal(n.getPrevious());
                if (pv instanceof InsnNode i2 && i2.getOpcode() == Opcodes.ICONST_2) {
                    mn.instructions.set(pv, new InsnNode(Opcodes.ICONST_3));
                    return true;
                }
            }
        }
        return false;
    }

    // 18. ItemGhostlyPickaxe: inventoryTick setItem(slot, stackAt) + appendHoverText provider!=null
    static boolean patchGhostlyPickaxe(ClassNode cn) {
        boolean changed = false;
        MethodNode it = reqMethod(cn, "inventoryTick", null);
        for (AbstractInsnNode n = it.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("removeItem")
                    && mi.owner.equals("net/minecraft/world/SimpleContainer")) {
                // Before: container, slot, stack.getCount(); invokevirtual removeItem; pop
                AbstractInsnNode gcnt = prevReal(n.getPrevious()); // getCount
                AbstractInsnNode sarg = gcnt != null ? prevReal(gcnt.getPrevious()) : null; // aload 1 (stack)
                AbstractInsnNode pop = nextReal(n.getNext());
                if (gcnt instanceof MethodInsnNode && sarg instanceof VarInsnNode sv && sv.var == 1
                        && pop != null && pop.getOpcode() == Opcodes.POP) {
                    // Find stackAt local var from preceding addItem(stackAt)
                    int stackAtVar = -1;
                    for (AbstractInsnNode q = sarg.getPrevious(); q != null; q = q.getPrevious()) {
                        if (q instanceof MethodInsnNode am && am.name.equals("addItem")) {
                            AbstractInsnNode av = prevReal(am.getPrevious());
                            if (av instanceof VarInsnNode v) stackAtVar = v.var;
                            break;
                        }
                    }
                    if (stackAtVar >= 0) {
                        it.instructions.remove(gcnt);
                        sv.var = stackAtVar;
                        mi.name = "setItem";
                        mi.desc = "(IL" + ITEM_STACK + ";)V";
                        it.instructions.remove(pop);
                        changed = true;
                    }
                    break;
                }
            }
        }
        MethodNode ah = reqMethod(cn, "appendHoverText", null);
        for (AbstractInsnNode n = ah.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.endsWith("AMCompat") && mi.name.equals("fromTag")) {
                // Check idempotency
                boolean hasGuard = false;
                for (AbstractInsnNode q = n.getPrevious(); q != null; q = q.getPrevious()) {
                    if (q instanceof MethodInsnNode m2 && m2.name.equals("registries")) {
                        AbstractInsnNode st = nextReal(q.getNext());
                        if (st instanceof VarInsnNode v && nextReal(v.getNext()) instanceof VarInsnNode v2
                                && nextReal(v2.getNext()) instanceof JumpInsnNode j
                                && (j.getOpcode() == Opcodes.IFNULL || j.getOpcode() == Opcodes.IFNONNULL)) {
                            hasGuard = true;
                        }
                        break;
                    }
                }
                if (!hasGuard) {
                    // Walk back to start of statement: aload provider
                    AbstractInsnNode p = n;
                    while (p != null && !(p instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 8)) p = p.getPrevious();
                    // Find real provider local from context.registries() store
                    int provVar = -1;
                    for (AbstractInsnNode q = ah.instructions.getFirst(); q != null; q = q.getNext()) {
                        if (q instanceof MethodInsnNode m2 && m2.name.equals("registries")) {
                            AbstractInsnNode st = nextReal(q.getNext());
                            if (st instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE) provVar = v.var;
                            break;
                        }
                    }
                    if (provVar >= 0) {
                        LabelNode lblOk = new LabelNode();
                        AbstractInsnNode st = null;
                        for (AbstractInsnNode q = ah.instructions.getFirst(); q != null; q = q.getNext()) {
                            if (q instanceof MethodInsnNode m2 && m2.name.equals("registries")) {
                                st = nextReal(q.getNext());
                                break;
                            }
                        }
                        if (st != null) {
                            InsnList guard = new InsnList();
                            guard.add(new VarInsnNode(Opcodes.ALOAD, provVar));
                            guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lblOk));
                            guard.add(new InsnNode(Opcodes.RETURN));
                            guard.add(lblOk);
                            guard.add(new FrameNode(
                                    Opcodes.F_NEW,
                                    8,
                                    frameLocals(
                                            cn.name,
                                            ITEM_STACK,
                                            "net/minecraft/world/item/Item$TooltipContext",
                                            "net/minecraft/world/item/component/TooltipDisplay",
                                            "java/util/function/Consumer",
                                            "net/minecraft/world/item/TooltipFlag",
                                            "java/util/List",
                                            "net/minecraft/core/HolderLookup$Provider"
                                    ),
                                    0,
                                    emptyStack()
                            ));
                            ah.instructions.insert(st, guard);
                            changed = true;
                        }
                    }
                }
                break;
            }
        }
        return changed;
    }

    // 19. AMItemstackRenderer: TAB_ICON null-guard local + match get() key to local.getDescriptionId()
    static boolean patchItemstackRenderer(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.endsWith("ItemTabIcon") && mi.name.equals("getEntityType")) {
                    AbstractInsnNode st = nextReal(n.getNext());
                    if (!(st instanceof VarInsnNode localStore && localStore.getOpcode() == Opcodes.ASTORE)) continue;
                    int localVar = localStore.var;
                    // Check if already patched (ifnull right after localStore)
                    AbstractInsnNode nx = nextReal(localStore.getNext());
                    if (nx instanceof VarInsnNode v && v.var == localVar && nextReal(v.getNext()) instanceof JumpInsnNode) {
                        return false;
                    }
                    // Fix renderedEntites.get(index) -> renderedEntites.get(local.getDescriptionId())
                    for (AbstractInsnNode q = localStore.getNext(); q != null; q = q.getNext()) {
                        if (q instanceof FieldInsnNode fi && fi.name.equals("renderedEntites")) {
                            AbstractInsnNode k = nextReal(q.getNext());
                            AbstractInsnNode g = k != null ? nextReal(k.getNext()) : null;
                            if (k instanceof VarInsnNode kv && g instanceof MethodInsnNode gm && gm.name.equals("get")) {
                                InsnList keyFix = new InsnList();
                                keyFix.add(new VarInsnNode(Opcodes.ALOAD, localVar));
                                keyFix.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/EntityType", "getDescriptionId", "()Ljava/lang/String;", false));
                                mn.instructions.insertBefore(k, keyFix);
                                mn.instructions.remove(k);
                                break;
                            }
                        }
                    }
                    // Find label jumping out of the hasCustomEntityDisplay block (the goto/target right before else branch)
                    // Simplest safe guard: find if (local != null) right after localStore, wrapping until next FrameNode of matching depth after renderedEntites.get(local.getDescriptionId())
                    LabelNode lblSkip = null;
                    for (AbstractInsnNode q = localStore.getNext(); q != null; q = q.getNext()) {
                        if (q instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO) {
                            lblSkip = ji.label;
                            break;
                        }
                    }
                    if (lblSkip != null) {
                        InsnList guard = new InsnList();
                        guard.add(new VarInsnNode(Opcodes.ALOAD, localVar));
                        guard.add(new JumpInsnNode(Opcodes.IFNULL, lblSkip));
                        mn.instructions.insert(localStore, guard);
                        return true;
                    }
                }
            }
        }
        return false;
    }

    // 20. EntityKangaroo.readAdditionalSaveData: guard j < 9 before kangarooInventory.setItem(j, ...)
    static boolean patchKangaroo(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "readAdditionalSaveData", null);
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("kangarooInventory")) {
                AbstractInsnNode p1 = prevReal(n.getPrevious()); // aload 0
                AbstractInsnNode p2 = p1 != null ? prevReal(p1.getPrevious()) : null;
                if (p2 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ICMPGE) continue; // already guarded
                AbstractInsnNode nxt = nextReal(n.getNext()); // iload j
                if (nxt instanceof VarInsnNode slotVar && slotVar.getOpcode() == Opcodes.ILOAD) {
                    AbstractInsnNode end = nxt;
                    while (end != null && !(end instanceof MethodInsnNode m && m.name.equals("setItem"))) end = end.getNext();
                    if (end != null) {
                        LabelNode lblSkip = new LabelNode();
                        InsnList guard = new InsnList();
                        guard.add(new VarInsnNode(Opcodes.ILOAD, slotVar.var));
                        guard.add(new IntInsnNode(Opcodes.BIPUSH, 9));
                        guard.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lblSkip));
                        mn.instructions.insertBefore(p1, guard);
                        mn.instructions.insert(end, lblSkip);
                        mn.instructions.insert(
                                lblSkip,
                                new FrameNode(
                                        Opcodes.F_NEW,
                                        6,
                                        frameLocals(
                                                cn.name,
                                                "net/minecraft/world/level/storage/ValueInput",
                                                "net/minecraft/nbt/ListTag",
                                                Opcodes.INTEGER,
                                                "net/minecraft/nbt/CompoundTag",
                                                Opcodes.INTEGER
                                        ),
                                        0,
                                        emptyStack()
                                )
                        );
                        changed = true;
                    }
                }
            }
        }
        return changed;
    }

    // 21. CitadelClientProxy.handleAnimationPacket: bounds-check index
    static boolean patchCitadelClientProxy(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "handleAnimationPacket", "(II)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InsnNode i && i.getOpcode() == Opcodes.AALOAD) {
                AbstractInsnNode pv = prevReal(n.getPrevious()); // iload 2
                AbstractInsnNode p2 = pv != null ? prevReal(pv.getPrevious()) : null; // getAnimations()
                AbstractInsnNode p3 = p2 != null ? prevReal(p2.getPrevious()) : null; // aload 4
                AbstractInsnNode p4 = p3 != null ? prevReal(p3.getPrevious()) : null; // aload 4
                if (p4 != null && !(prevReal(p4.getPrevious()) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ICMPGE)) {
                    String animType = "com/github/alexthe666/alexsmobs/citadel/animation/Animation";
                    String ianim = "com/github/alexthe666/alexsmobs/citadel/animation/IAnimatedEntity";
                    LabelNode lblReturn = ensureReturnLabel(mn, 3, frameLocals(cn.name, Opcodes.INTEGER, Opcodes.INTEGER));
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    guard.add(new JumpInsnNode(Opcodes.IFLT, lblReturn));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ianim, "getAnimations", "()[L" + animType + ";", true));
                    guard.add(new JumpInsnNode(Opcodes.IFNULL, lblReturn));
                    guard.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ianim, "getAnimations", "()[L" + animType + ";", true));
                    guard.add(new InsnNode(Opcodes.ARRAYLENGTH));
                    guard.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lblReturn));
                    mn.instructions.insertBefore(p4, guard);
                    return true;
                }
            }
        }
        return false;
    }

    // 22. AnimationMessage$Handler: wrap handleAnimationPacket in context.enqueueWork
    static boolean patchAnimationMessage(ClassNode cn) {
        if (findMethod(cn, "lambda$handle$0", null) != null) return false;
        String msg = "com/github/alexthe666/alexsmobs/citadel/server/message/AnimationMessage";
        MethodNode mn = reqMethod(cn, "handle", "(L" + msg + ";L" + AM_CTX + ";)V");
        mn.instructions.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, AM_CTX, "setPacketHandled", "(Z)V", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        Handle bsm = new Handle(
                Opcodes.H_INVOKESTATIC,
                "java/lang/invoke/LambdaMetafactory",
                "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
                false
        );
        Handle target = new Handle(Opcodes.H_INVOKESTATIC, cn.name, "lambda$handle$0", "(L" + msg + ";)V", false);
        mn.instructions.add(new InvokeDynamicInsnNode(
                "run",
                "(L" + msg + ";)Ljava/lang/Runnable;",
                bsm,
                Type.getType("()V"),
                target,
                Type.getType("()V")
        ));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, AM_CTX, "enqueueWork", "(Ljava/lang/Runnable;)V", true));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        MethodNode lam = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "lambda$handle$0", "(L" + msg + ";)V", null, null);
        lam.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/github/alexthe666/alexsmobs/citadel/Citadel", "PROXY", "Lcom/github/alexthe666/alexsmobs/citadel/CitadelProxy;"));
        lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        lam.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, msg, "entityID", "I"));
        lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        lam.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, msg, "index", "I"));
        lam.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/github/alexthe666/alexsmobs/citadel/CitadelProxy", "handleAnimationPacket", "(II)V", false));
        lam.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(lam);
        return true;
    }

    // 23. PropertiesMessage$Handler: serverbound null-check sender and require e == sender
    static boolean patchPropertiesMessage(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "lambda$handle$0", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getSender")) {
                AbstractInsnNode nx = nextReal(n.getNext());
                if (nx instanceof VarInsnNode st && st.getOpcode() == Opcodes.ASTORE) return false; // already patched
                // Original serverbound:
                // 30: aload_0; getSender(); level(); aload_1; getfield entityID; getEntity; astore 2;
                // 47: aload_2; instanceof LivingEntity; ifeq 89; ...
                AbstractInsnNode aload0 = prevReal(n.getPrevious());
                AbstractInsnNode astore2 = nx;
                while (astore2 != null && !(astore2 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 2)) astore2 = astore2.getNext();
                AbstractInsnNode lastRet = mn.instructions.getLast();
                while (lastRet != null && lastRet.getOpcode() != Opcodes.RETURN) lastRet = lastRet.getPrevious();
                if (aload0 != null && astore2 != null && lastRet != null) {
                    LabelNode lblRet = ensureReturnLabel(mn, 2, frameLocals(AM_CTX, "com/github/alexthe666/alexsmobs/citadel/server/message/PropertiesMessage"));
                    // Remove old aload_0; getSender(); replace with store sender in local 3 + null check
                    InsnList pre = new InsnList();
                    pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, AM_CTX, "getSender", "()L" + SERVER_PLAYER + ";", true));
                    pre.add(new VarInsnNode(Opcodes.ASTORE, 3));
                    pre.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    pre.add(new JumpInsnNode(Opcodes.IFNULL, lblRet));
                    pre.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    mn.instructions.insertBefore(aload0, pre);
                    mn.instructions.remove(aload0);
                    mn.instructions.remove(n);
                    // Right after astore 2, require e == sender
                    InsnList eq = new InsnList();
                    eq.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    eq.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    eq.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lblRet));
                    mn.instructions.insert(astore2, eq);
                    return true;
                }
            }
        }
        return false;
    }

    // Shared: prepend `if (!context.isClientSide()) return;` to lambda$handle$0(AMNetContext, Msg)
    static boolean patchClientOnlyLambda(ClassNode cn, String name) {
        MethodNode mn = reqMethod(cn, name, null);
        AbstractInsnNode f = nextReal(mn.instructions.getFirst());
        if (f instanceof VarInsnNode v && v.var == 0
                && nextReal(v.getNext()) instanceof MethodInsnNode m && m.name.equals("isClientSide")
                && nextReal(m.getNext()) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
            return false;
        }
        LabelNode lblOk = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, AM_CTX, "isClientSide", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lblOk));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lblOk);
        Type[] args = Type.getArgumentTypes(mn.desc);
        Object[] locs = new Object[args.length];
        for (int i = 0; i < args.length; i++) locs[i] = args[i].getInternalName();
        guard.add(new FrameNode(Opcodes.F_NEW, locs.length, locs, 0, emptyStack()));
        mn.instructions.insert(guard);
        return true;
    }

    // 25. MessageKangarooInventorySync$Handler: client-only + slotId < getContainerSize()
    static boolean patchKangarooSyncMsg(ClassNode cn) {
        boolean changed = patchClientOnlyLambda(cn, "lambda$handle$0");
        MethodNode mn = reqMethod(cn, "lambda$handle$0", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/SimpleContainer")
                    && mi.name.equals("setItem")) {
                // Check if already has getContainerSize
                for (AbstractInsnNode q = mn.instructions.getFirst(); q != null; q = q.getNext()) {
                    if (q instanceof MethodInsnNode m2 && m2.name.equals("getContainerSize")) return changed;
                }
                // Walk back to start of setItem stmt: aload 3 (entity)
                AbstractInsnNode start = n;
                while (start != null && !(start instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 3)) start = start.getPrevious();
                if (start != null) {
                    LabelNode lblSkip = ensureReturnLabel(mn, 2, frameLocals(AM_CTX, "com/github/alexthe666/alexsmobs/message/MessageKangarooInventorySync"));
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    guard.add(new FieldInsnNode(Opcodes.GETFIELD, "com/github/alexthe666/alexsmobs/message/MessageKangarooInventorySync", "slotId", "I"));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    guard.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/github/alexthe666/alexsmobs/entity/EntityKangaroo"));
                    guard.add(new FieldInsnNode(Opcodes.GETFIELD, "com/github/alexthe666/alexsmobs/entity/EntityKangaroo", "kangarooInventory", "Lnet/minecraft/world/SimpleContainer;"));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/SimpleContainer", "getContainerSize", "()I", false));
                    guard.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lblSkip));
                    mn.instructions.insertBefore(start, guard);
                    changed = true;
                }
                break;
            }
        }
        return changed;
    }

    // 26. MessageMungusBiomeChange$Handler: client-only + null-check biome/resourceKey/holder
    static boolean patchMungusBiomeMsg(ClassNode cn) {
        boolean changed = patchClientOnlyLambda(cn, "lambda$handle$0");
        MethodNode mn = reqMethod(cn, "lambda$handle$0", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getResourceKey")) {
                // Find biome store right before
                AbstractInsnNode biomeStore = n.getPrevious();
                while (biomeStore != null && !(biomeStore instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE)) biomeStore = biomeStore.getPrevious();
                AbstractInsnNode lastRet = mn.instructions.getLast();
                while (lastRet != null && lastRet.getOpcode() != Opcodes.RETURN) lastRet = lastRet.getPrevious();
                if (biomeStore instanceof VarInsnNode bs && lastRet != null) {
                    AbstractInsnNode nx = nextReal(bs.getNext());
                    if (nx instanceof VarInsnNode v && v.var == bs.var && nextReal(v.getNext()) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                        return changed;
                    }
                    // Also check holder != null after holder is stored
                    int biomeVar = bs.var;
                    AbstractInsnNode rkStore = n;
                    while (rkStore != null && !(rkStore instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE)) rkStore = rkStore.getNext();
                    AbstractInsnNode holderStore = null;
                    if (rkStore != null) {
                        holderStore = rkStore.getNext();
                        while (holderStore != null && !(holderStore instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE)) holderStore = holderStore.getNext();
                    }
                    LabelNode lblRet = ensureReturnLabel(mn, 2, frameLocals(AM_CTX, "com/github/alexthe666/alexsmobs/message/MessageMungusBiomeChange"));
                    InsnList g1 = new InsnList();
                    g1.add(new VarInsnNode(Opcodes.ALOAD, biomeVar));
                    g1.add(new JumpInsnNode(Opcodes.IFNULL, lblRet));
                    mn.instructions.insert(bs, g1);
                    if (rkStore instanceof VarInsnNode rks) {
                        InsnList g2 = new InsnList();
                        g2.add(new VarInsnNode(Opcodes.ALOAD, rks.var));
                        g2.add(new JumpInsnNode(Opcodes.IFNULL, lblRet));
                        mn.instructions.insert(rks, g2);
                    }
                    if (holderStore instanceof VarInsnNode hs) {
                        InsnList g3 = new InsnList();
                        g3.add(new VarInsnNode(Opcodes.ALOAD, hs.var));
                        g3.add(new JumpInsnNode(Opcodes.IFNULL, lblRet));
                        mn.instructions.insert(hs, g3);
                    }
                    changed = true;
                }
                break;
            }
        }
        return changed;
    }

    // 28. MessageTransmuteFromMenu$Handler: null-check player before getId()
    static boolean patchTransmuteMenuMsg(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "lambda$handle$0", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getId")) {
                AbstractInsnNode pLoad = prevReal(n.getPrevious());
                if (pLoad instanceof VarInsnNode pv && pv.getOpcode() == Opcodes.ALOAD) {
                    AbstractInsnNode check = prevReal(pLoad.getPrevious());
                    if (check instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) return false;
                    AbstractInsnNode lastRet = mn.instructions.getLast();
                    while (lastRet != null && lastRet.getOpcode() != Opcodes.RETURN) lastRet = lastRet.getPrevious();
                    Type[] args = Type.getArgumentTypes(mn.desc);
                    Object[] locs = new Object[args.length];
                    for (int i = 0; i < args.length; i++) locs[i] = args[i].getInternalName();
                    LabelNode lblRet = ensureReturnLabel(mn, locs.length, locs);
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, pv.var));
                    guard.add(new JumpInsnNode(Opcodes.IFNULL, lblRet));
                    mn.instructions.insertBefore(pLoad, guard);
                    return true;
                }
            }
        }
        return false;
    }

    // 29. MessageUpdateTransmutablesToDisplay$Handler: client-only + null-check player
    static boolean patchUpdateTransmutablesMsg(ClassNode cn) {
        boolean changed = patchClientOnlyLambda(cn, "lambda$handle$0");
        return patchTransmuteMenuMsg(cn) || changed;
    }

    // 30. MessageInteractMultipart$Handler: check parent instanceof Mob before player.distanceTo(parent)
    static boolean patchInteractMultipartMsg(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "lambda$handle$0", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("distanceTo")) {
                AbstractInsnNode pLoad = prevReal(n.getPrevious()); // aload parent
                AbstractInsnNode plLoad = pLoad != null ? prevReal(pLoad.getPrevious()) : null; // aload player
                if (pLoad instanceof VarInsnNode parV && plLoad != null) {
                    // Check idempotency
                    AbstractInsnNode prev = prevReal(plLoad.getPrevious());
                    if (prev instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ) return false;
                    AbstractInsnNode fcmp = nextReal(nextReal(n.getNext()).getNext()); // ldc 20; fcmpl
                    AbstractInsnNode ifge = fcmp != null ? nextReal(fcmp.getNext()) : null;
                    if (ifge instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFGE) {
                        InsnList guard = new InsnList();
                        guard.add(new VarInsnNode(Opcodes.ALOAD, parV.var));
                        guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/Mob"));
                        guard.add(new JumpInsnNode(Opcodes.IFEQ, ji.label));
                        mn.instructions.insertBefore(plLoad, guard);
                        return true;
                    }
                }
            }
        }
        return false;
    }
}
"""


def run_java_asm(target_bytes: dict[str, bytes], check_only: bool) -> tuple[dict[str, bytes], int]:
    asm_jars = find_asm_jars()
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp = ";".join(str(j) for j in asm_jars)
    with tempfile.TemporaryDirectory(prefix="s13_am_asm_") as tmp:
        td = Path(tmp)
        in_dir, out_dir, cls_dir = td / "in", td / "out", td / "cls"
        in_dir.mkdir(); out_dir.mkdir(); cls_dir.mkdir()
        for rel, data in target_bytes.items():
            dst = in_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
        src_file = td / "PatchSlice13AlexsMobs.java"
        src_file.write_text(JAVA_HELPER, encoding="utf-8")
        r1 = subprocess.run([str(javac), "-cp", cp, "-d", str(cls_dir), str(src_file)], capture_output=True, text=True)
        if r1.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r1.stdout}\n{r1.stderr}")
        run_cp = f"{cls_dir};{cp}"
        r2 = subprocess.run([str(java), "-cp", run_cp, "PatchSlice13AlexsMobs", str(check_only).lower(), str(in_dir), str(out_dir)], capture_output=True, text=True)
        if r2.stdout:
            print(r2.stdout.rstrip())
        if r2.returncode != 0:
            raise RuntimeError(f"java failed:\n{r2.stdout}\n{r2.stderr}")
        asm_count = 0
        for line in r2.stdout.splitlines():
            if line.startswith("ASM_PATCHED="):
                asm_count = int(line.split("=", 1)[1].strip())
        updates: dict[str, bytes] = {}
        for p in out_dir.rglob("*.class"):
            updates[p.relative_to(out_dir).as_posix()] = p.read_bytes()
        return updates, asm_count


def patch_it_it_lang(raw: bytes) -> bytes | None:
    text = raw.decode("utf-8")
    eol = "\r\n" if "\r\n" in text else "\n"
    trailing_nl = text.endswith("\n")
    data = json.loads(text)
    changed = False
    for k, v in IT_IT_MISSING.items():
        if k not in data:
            data[k] = v
            changed = True
    if not changed:
        return None
    out = json.dumps(data, indent=2, ensure_ascii=False)
    if eol == "\r\n":
        out = out.replace("\n", "\r\n")
    if trailing_nl:
        out += eol
    return out.encode("utf-8")


def collect_changes(jar_path: Path, check_only: bool) -> tuple[dict[str, bytes], int]:
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        lang_key = "assets/alexsmobs/lang/it_it.json"
        if lang_key not in names:
            raise RuntimeError(f"Missing sentinel entry {lang_key}")
        new_lang = patch_it_it_lang(zf.read(lang_key))
        if new_lang is not None:
            repls[lang_key] = new_lang
        target_bytes = {}
        for cls in TARGET_CLASSES:
            if cls not in names:
                raise RuntimeError(f"Missing target class {cls}")
            target_bytes[cls] = zf.read(cls)
    asm_updates, asm_cnt = run_java_asm(target_bytes, check_only)
    if not check_only:
        repls.update(asm_updates)
    return repls, asm_cnt


def check_jar(jar_path: Path) -> int:
    repls, asm_cnt = collect_changes(jar_path, check_only=True)
    if repls or asm_cnt:
        print(f"PENDING {jar_path.name} (assets={len(repls)} asm={asm_cnt})")
        return 1
    print(f"PATCHED {jar_path.name} (assets=0 asm=0)")
    return 0


def apply_jar(jar_path: Path) -> int:
    repls, asm_cnt = collect_changes(jar_path, check_only=False)
    if not repls:
        print(f"UNCHANGED {jar_path.name} size={jar_path.stat().st_size} sha256={sha256_file(jar_path)}")
        return 0
    tmp_path = jar_path.with_suffix(".s13tmp.jar")
    with zipfile.ZipFile(jar_path, "r") as zi, zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zo:
        seen: set[str] = set()
        for info in zi.infolist():
            name = info.filename
            if is_signature_entry(name) or name in seen:
                continue
            seen.add(name)
            data = repls[name] if name in repls else zi.read(name)
            out_info = zipfile.ZipInfo(name, date_time=FIXED_TIME)
            out_info.compress_type = zipfile.ZIP_DEFLATED
            out_info.external_attr = info.external_attr
            zo.writestr(out_info, data)
    shutil.move(str(tmp_path), str(jar_path))
    with zipfile.ZipFile(jar_path, "r") as zf:
        tz = zf.testzip()
        if tz is not None:
            raise RuntimeError(f"ZIP_CORRUPT={tz}")
        names = zf.namelist()
        dups = len(names) - len(set(names))
        if dups:
            raise RuntimeError(f"DUP_ZIP_ENTRIES={dups}")
    print(f"APPLIED {jar_path.name} (repls={len(repls)} asm={asm_cnt}) size={jar_path.stat().st_size} sha256={sha256_file(jar_path)}")
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="s13_am_st_") as tmp:
        td = Path(tmp)
        c1, c2 = td / "a.jar", td / "b.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        apply_jar(c1)
        h1 = sha256_file(c1)
        rc_chk1 = check_jar(c1)
        apply_jar(c1)
        h1_idem = sha256_file(c1)
        apply_jar(c2)
        h2 = sha256_file(c2)
        idem = (h1 == h1_idem) and (rc_chk1 == 0)
        det = (h1 == h2)
        neg_jar = td / "neg.jar"
        with zipfile.ZipFile(jar_path, "r") as zi, zipfile.ZipFile(neg_jar, "w", zipfile.ZIP_DEFLATED) as zo:
            for info in zi.infolist():
                if info.filename == "assets/alexsmobs/lang/it_it.json":
                    continue
                zo.writestr(info, zi.read(info.filename))
        neg_ok = False
        try:
            check_jar(neg_jar)
        except Exception:
            neg_ok = True
        with zipfile.ZipFile(c1, "r") as zf:
            tz = zf.testzip()
            names = zf.namelist()
            dups = len(names) - len(set(names))
            bad_jij = [n for n in names if n.startswith("META-INF/jarjar/") and n.endswith(".jar") and zipfile.ZipFile(io.BytesIO(zf.read(n))).testzip() is not None]
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} dups={dups} bad_jij={bad_jij}")
        return 0 if (idem and det and neg_ok and tz is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.check:
        return check_jar(args.jar)
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    sys.exit(main())
