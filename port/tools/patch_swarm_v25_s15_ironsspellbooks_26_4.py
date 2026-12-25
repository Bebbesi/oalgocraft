#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + NBT + asset patcher for IronsSpellbooks-Suite-26.4.jar
(Wave 3 Slice 15 — covers all 7 submods in the suite).

Fixes proven P0/P1 bugs verified in bytecode & MC 26.4 APIs:
  [irons_spellbooks]
   1. `ClientRenderCache.<clinit>`: replaces missing `org/apache/commons/compress/utils/Lists.newArrayList()`
      with `new ArrayList<>()`.
   2. `AlchemistCauldronTile`: fixes off-by-one `pSlot <= size` -> `< size` in `getItem`,
      `removeItemNoUpdate`, `setItem`; replaces fixed-size `NonNullList.remove(pSlot)` with
      `ContainerHelper.takeItem(inputItems, pSlot)`; null-checks `ISpellContainer.get` & `getSpellAtIndex(0)`
      in `getInkFromScroll`.
   3. `ScrollForgeTile.setRecipeSpell`: null-checks `this.menu`.
   4. `ScrollForgeScreen.extractBackground`: avoids `0.0F / 0.0F = NaN` when `totalRowCount() <= 3`.
   5. `ScrollForgeScreen$SpellCardInfo.trimText`: guards empty `splitLines` before `.get(0)`.
   6. `InscriptionTableScreen.onSpellBookSlotChanged`: null-checks `ISpellContainer.get`.
   7. `SpellBarOverlay$Anchor.<clinit>`: fixes `TopRight(0, 1)` -> `TopRight(1, 0)`.
   8. `TeleportationAmuletItem.lambda$handleCurse$0`: uses `handler.findCurio(id, index)` instead of
      indexing flattened `getEquippedCurios()` with per-type slot index.
   9. `ClientMagicData.resetClientCastState`: null-checks `Minecraft.getInstance().player` before `.getUUID()`.
  10. `AquiferHelper`: `getOrCacheStructures` double-checks `if (!cached)` inside lock and publishes
      an immutable `Set.copyOf` snapshot into a `volatile` field; `clearCache` synchronizes on
      `structuresToTrack` and resets `structuresInterruptingAquifers = Set.of()` (avoids
      `UnsupportedOperationException` on `ImmutableCollection.clear()` at shutdown).
  11. `PortalManager`: null-checks `portalLookup.remove(connectedUUID)` in `killPortal`; uses
      `Objects.equals` instead of `==` on UUIDs in `lambda$tryCancelRecast$0`.
  12. `PocketDimensionSpell.onCast`: calls `maybeGeneratePocketRoom` only after `pocketLevel != null`.
  13. 13 armor-stand structure NBTs (`catacombs/throne_room/throne_armor_stand.nbt` + 12
      `citadel/armor_stands/*/*.nbt`): migrates `spawnPos` from `TAG_Compound {X,Y,Z}` to
      `TAG_List<TAG_Double> [X,Y,Z]` matching MC 26.4 `Vec3.CODEC`.

  [aces_spell_utils]
  14. `LootBagItem.use`: shrinks `player.getItemInHand(usedHand)` instead of `getMainHandItem()`.
  15. `AcesSpellUtilsServerEvents`: sends victim mana sync packet to `victim` (not attacker) in
      `manaStealEvent`; reads `targetFood.getFoodLevel()` in `hungerStealEvent`; guards
      `baseResist <= 0.0` in `spellResPenetrationEvent`.
  16. `AbstractDomainEntity.canTarget`: compares `tame.getOwner()` and `proj.getOwner()` to
      `this.getOwner()` instead of self.

  [cataclysm_spellbooks]
  17. `ServerEvents.onLivingTickEvent`: replaces exponential `speed * (1 + 0.1*lvl)` per tick in
      water/rain with bounded `baseSpeed * (1 + 0.1*lvl)` from `Attributes.MOVEMENT_SPEED`.
  18. `AbyssalSlashSpell.spawnParticles`: guards `(ServerLevel) entity.level()` with `instanceof ServerLevel`.
  19. `TectonicTrembleSpell.doKnockback`: fixes `diffX / diffZ` -> `diffX / power`.
  20. `HellishBladeProjectile`: null-checks `getItemBlockingWith()`; guards `EarthquakeAoe` spawn in
      `onHit` with `!level().isClientSide()` and `setOwner(this.getOwner())`.

  [voicespells]
  21. `OalgoReflectCache.invoke`: fixes `MethodHandle.invokeExact` descriptor to `(Object,[Object;)Object`
      (fixes guaranteed `WrongMethodTypeException` on every voice cast).
  22. `AudioDevicesScreen.mouseClicked`: SDL3 left button `1` instead of `0`.
  23. `NeonCycle.mouseClicked`: SDL3 right button `3` instead of `1`.

  [irons_lib]
  24. `AbstractStatueBlock.setPlacedBy`: uses `setBlock` flag `18` instead of `3` so multi-block
      statues do not self-destruct via `updateShape`.
  25. `TransmogTableMenu`: packs color as `-(c + 1)` and unpacks as `-(r + 1)` so `#000000` works.
  26. `SelectStatuePosePacket.lambda$handle$0`: guards `level.isLoaded(pos)` and reach `<= 64.0`.
  27. `Color.alpha`: uses unsigned `>>> 24` instead of signed `>> 24`.

  [azurelib]
  28. `DieRoll.get` & `DieRollInteger.get`: fixes infinite loop (`i++`) and roll range math.
  29. `CharValue$Adapter.encodeToBuffer`: casts to `Character` instead of `Integer` (fixes CCE).
  30. `AzListStreamCodec.{encode,decode}`: uses `writeVarInt`/`readVarInt` instead of signed byte.
  31. `GsonFormat.readFile`: rethrows `ConfigReadException` directly instead of wrapping in `RuntimeException`.
  32. `assets/azurelib/lang/en_us.json`: removes duplicate keys `disableOptifineWarning` (typo line)
      and `open_mods_folder`.

  [playerAnim]
  33. `ArmorFeatureRendererMixin.modifyArmorVisibility`: guards with
      `state instanceof IPlayerAnimationState && playerAnimator$isCameraEntity()`.
  34. `LivingEntityRendererMixin`: guards `(PlayerModel) this.model` with `instanceof PlayerModel`.

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS` (never `COMPUTE_FRAMES`),
`CheckClassAdapter`, and `BasicVerifier`. Preserves `ZIP_STORED` on nested jarjar JARs.
"""

from __future__ import annotations

import argparse
import gzip
import io
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\IronsSpellbooks-Suite-26.4.jar")

TARGET_CLASSES = (
    # irons_spellbooks
    "io/redspace/ironsspellbooks/player/ClientRenderCache.class",
    "io/redspace/ironsspellbooks/block/alchemist_cauldron/AlchemistCauldronTile.class",
    "io/redspace/ironsspellbooks/block/scroll_forge/ScrollForgeTile.class",
    "io/redspace/ironsspellbooks/gui/scroll_forge/ScrollForgeScreen.class",
    "io/redspace/ironsspellbooks/gui/scroll_forge/ScrollForgeScreen$SpellCardInfo.class",
    "io/redspace/ironsspellbooks/gui/inscription_table/InscriptionTableScreen.class",
    "io/redspace/ironsspellbooks/gui/overlays/SpellBarOverlay$Anchor.class",
    "io/redspace/ironsspellbooks/item/curios/TeleportationAmuletItem.class",
    "io/redspace/ironsspellbooks/player/ClientMagicData.class",
    "io/redspace/ironsspellbooks/worldgen/AquiferHelper.class",
    "io/redspace/ironsspellbooks/capabilities/magic/PortalManager.class",
    "io/redspace/ironsspellbooks/spells/eldritch/PocketDimensionSpell.class",
    # aces_spell_utils
    "net/acetheeldritchking/aces_spell_utils/items/custom/LootBagItem.class",
    "net/acetheeldritchking/aces_spell_utils/events/AcesSpellUtilsServerEvents.class",
    "net/acetheeldritchking/aces_spell_utils/entity/spells/AbstractDomainEntity.class",
    # cataclysm_spellbooks
    "net/acetheeldritchking/cataclysm_spellbooks/events/ServerEvents.class",
    "net/acetheeldritchking/cataclysm_spellbooks/spells/abyssal/AbyssalSlashSpell.class",
    "net/acetheeldritchking/cataclysm_spellbooks/spells/fire/TectonicTrembleSpell.class",
    "net/acetheeldritchking/cataclysm_spellbooks/entity/spells/hellish_blade/HellishBladeProjectile.class",
    # voicespells
    "com/niko/voicespells/spells/OalgoReflectCache.class",
    "com/niko/voicespells/client/AudioDevicesScreen.class",
    "com/niko/voicespells/client/NeonCycle.class",
    # irons_lib
    "io/redspace/ironslib/statue/block/statue_block/AbstractStatueBlock.class",
    "io/redspace/ironslib/transmog/block/transmog_table/TransmogTableMenu.class",
    "io/redspace/ironslib/internal/network/packet/SelectStatuePosePacket.class",
    "io/redspace/ironslib/util/Color.class",
    # azurelib
    "mod/azure/azurelib/core/math/functions/utility/DieRoll.class",
    "mod/azure/azurelib/core/math/functions/utility/DieRollInteger.class",
    "mod/azure/azurelib/config/value/CharValue$Adapter.class",
    "mod/azure/azurelib/util/codec/AzListStreamCodec.class",
    "mod/azure/azurelib/config/format/GsonFormat.class",
    # playerAnim
    "dev/kosmx/playerAnim/mixin/ArmorFeatureRendererMixin.class",
    "dev/kosmx/playerAnim/mixin/LivingEntityRendererMixin.class",
)

ARMOR_STAND_NBTS = (
    "data/irons_spellbooks/structure/catacombs/throne_room/throne_armor_stand.nbt",
    "data/irons_spellbooks/structure/citadel/armor_stands/default/flamberge.nbt",
    "data/irons_spellbooks/structure/citadel/armor_stands/default/heavy.nbt",
    "data/irons_spellbooks/structure/citadel/armor_stands/default/light.nbt",
    "data/irons_spellbooks/structure/citadel/armor_stands/heroic/flamberge.nbt",
    "data/irons_spellbooks/structure/citadel/armor_stands/heroic/heavy.nbt",
    "data/irons_spellbooks/structure/citadel/armor_stands/heroic/light.nbt",
    "data/irons_spellbooks/structure/citadel/armor_stands/kneeling/flamberge.nbt",
    "data/irons_spellbooks/structure/citadel/armor_stands/kneeling/heavy.nbt",
    "data/irons_spellbooks/structure/citadel/armor_stands/kneeling/light.nbt",
    "data/irons_spellbooks/structure/citadel/armor_stands/stoic/flamberge.nbt",
    "data/irons_spellbooks/structure/citadel/armor_stands/stoic/heavy.nbt",
    "data/irons_spellbooks/structure/citadel/armor_stands/stoic/light.nbt",
)

AZURE_LANG = "assets/azurelib/lang/en_us.json"

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchS15Irons {
    static final String F_S15 = "oalgo$s15Patched";

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (f.name.equals(name)) return true;
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) if (m.name.equals(name)) return true;
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, F_S15)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                F_S15, "Z", null, Boolean.TRUE));
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getPrevious();
        return n;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getNext();
        return n;
    }

    static boolean isIconst(AbstractInsnNode n, int val) {
        if (n == null) return false;
        if (val >= -1 && val <= 5) return n.getOpcode() == Opcodes.ICONST_0 + val;
        if (n instanceof IntInsnNode ii) return ii.operand == val;
        return false;
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static void cleanupBackToBackFrames(MethodNode mn) {
        FrameNode prev = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nx = n.getNext();
            if (n instanceof FrameNode fn) {
                if (prev != null) mn.instructions.remove(prev);
                prev = fn;
            } else if (!(n instanceof LabelNode) && !(n instanceof LineNumberNode)) {
                prev = null;
            }
            n = nx;
        }
    }

    static byte[] emitVerified(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    // 1. ClientRenderCache.<clinit>: commons-compress Lists.newArrayList() -> new ArrayList<>()
    static byte[] patchClientRenderCache(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "<clinit>", "()V");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nx = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals("org/apache/commons/compress/utils/Lists")
                && mi.name.equals("newArrayList")) {
                InsnList rep = new InsnList();
                rep.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                rep.add(new InsnNode(Opcodes.DUP));
                rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
                mn.instructions.insertBefore(mi, rep);
                mn.instructions.remove(mi);
                fixed++;
            }
            n = nx;
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 commons-compress Lists.newArrayList in ClientRenderCache, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 2. AlchemistCauldronTile
    static byte[] patchAlchemistCauldron(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, "oalgo$getInkSafe")) return null;
        if (checkOnly) return new byte[0];

        int boundsFixed = 0, removeFixed = 0;
        for (String mname : new String[]{"getItem", "removeItemNoUpdate", "setItem"}) {
            for (MethodNode mn : cn.methods) {
                if (!mn.name.equals(mname)) continue;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPGT
                        && prevReal(ji) instanceof MethodInsnNode ms && ms.owner.equals("net/minecraft/core/NonNullList") && ms.name.equals("size")) {
                        ji.setOpcode(Opcodes.IF_ICMPGE);
                        boundsFixed++;
                    }
                    if (mname.equals("removeItemNoUpdate") && n instanceof MethodInsnNode mr
                        && mr.owner.equals("net/minecraft/core/NonNullList") && mr.name.equals("remove") && mr.desc.equals("(I)Ljava/lang/Object;")) {
                        mr.setOpcode(Opcodes.INVOKESTATIC);
                        mr.owner = "net/minecraft/world/ContainerHelper";
                        mr.name = "takeItem";
                        mr.desc = "(Ljava/util/List;I)Lnet/minecraft/world/item/ItemStack;";
                        removeFixed++;
                    }
                }
            }
        }
        if (boundsFixed != 3 || removeFixed != 1) {
            throw new IllegalStateException("AlchemistCauldronTile mismatch: bounds=" + boundsFixed + " remove=" + removeFixed);
        }

        // Guard getInkFromScroll(ItemStack) against null ISpellContainer / null SpellData
        MethodNode ink = findMethod(cn, "getInkFromScroll", "(Lnet/minecraft/world/item/ItemStack;)Lio/redspace/ironsspellbooks/item/InkItem;");
        ink.instructions.clear();
        ink.tryCatchBlocks.clear();
        ink.localVariables = null;
        ink.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ink.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getInkSafe",
            "(Lnet/minecraft/world/item/ItemStack;)Lio/redspace/ironsspellbooks/item/InkItem;", false));
        ink.instructions.add(new InsnNode(Opcodes.ARETURN));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getInkSafe", "(Lnet/minecraft/world/item/ItemStack;)Lio/redspace/ironsspellbooks/item/InkItem;", null, null);
        LabelNode lDef = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "io/redspace/ironsspellbooks/api/spells/ISpellContainer", "get",
            "(Lnet/minecraft/world/item/ItemStack;)Lio/redspace/ironsspellbooks/api/spells/ISpellContainer;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lDef));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "io/redspace/ironsspellbooks/api/spells/ISpellContainer", "getSpellAtIndex",
            "(I)Lio/redspace/ironsspellbooks/api/spells/SpellData;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lDef));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "io/redspace/ironsspellbooks/api/spells/SpellData", "getSpell",
            "()Lio/redspace/ironsspellbooks/api/spells/AbstractSpell;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "io/redspace/ironsspellbooks/api/spells/SpellData", "getLevel", "()I", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "io/redspace/ironsspellbooks/api/spells/AbstractSpell", "getRarity",
            "(I)Lio/redspace/ironsspellbooks/api/spells/SpellRarity;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "io/redspace/ironsspellbooks/item/InkItem", "getInkForRarity",
            "(Lio/redspace/ironsspellbooks/api/spells/SpellRarity;)Lio/redspace/ironsspellbooks/item/InkItem;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lDef);
        h.instructions.add(fNew(new Object[]{"net/minecraft/world/item/ItemStack"}, new Object[]{}));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "io/redspace/ironsspellbooks/api/spells/SpellRarity", "COMMON",
            "Lio/redspace/ironsspellbooks/api/spells/SpellRarity;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "io/redspace/ironsspellbooks/item/InkItem", "getInkForRarity",
            "(Lio/redspace/ironsspellbooks/api/spells/SpellRarity;)Lio/redspace/ironsspellbooks/item/InkItem;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // 3. ScrollForgeTile.setRecipeSpell: null-check this.menu
    static byte[] patchScrollForgeTile(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "setRecipeSpell", "(Ljava/lang/String;)V");
        LabelNode lOk = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "menu", "Lio/redspace/ironsspellbooks/gui/scroll_forge/ScrollForgeMenu;"));
        g.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(lOk);
        g.add(fNew(new Object[]{cn.name, "java/lang/String"}, new Object[]{}));
        mn.instructions.insert(g);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 4. ScrollForgeScreen.extractBackground: safe scroll fraction when totalRowCount <= 3
    static byte[] patchScrollForgeScreen(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, "oalgo$scrollFrac")) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "extractBackground", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nx = n.getNext();
            if (n.getOpcode() == Opcodes.FDIV && prevReal(n).getOpcode() == Opcodes.I2F
                && prevReal(prevReal(n)).getOpcode() == Opcodes.ISUB
                && isIconst(prevReal(prevReal(prevReal(n))), 3)) {
                // Replace `i2f; aload 0; totalRowCount; iconst_3; isub; i2f; fdiv` with helper call
                AbstractInsnNode a0 = prevReal(n); // i2f
                AbstractInsnNode a1 = prevReal(a0); // isub
                AbstractInsnNode a2 = prevReal(a1); // iconst_3
                AbstractInsnNode a3 = prevReal(a2); // totalRowCount
                AbstractInsnNode a4 = prevReal(a3); // aload 0
                AbstractInsnNode a5 = prevReal(a4); // i2f
                mn.instructions.insertBefore(a5, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$scrollFrac", "(II)F", false));
                // Push totalRowCount before helper call (scrollOffset is already on stack right before a5!)
                AbstractInsnNode call = a5.getPrevious();
                InsnList arg2 = new InsnList();
                arg2.add(new VarInsnNode(Opcodes.ALOAD, 0));
                arg2.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "totalRowCount", "()I", false));
                mn.instructions.insertBefore(call, arg2);
                for (AbstractInsnNode r : new AbstractInsnNode[]{a5, a4, a3, a2, a1, a0, n}) mn.instructions.remove(r);
                fixed++;
                break;
            }
            n = nx;
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 scroll fdiv in ScrollForgeScreen.extractBackground");

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$scrollFrac", "(II)F", null, null);
        LabelNode lZero = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new InsnNode(Opcodes.ICONST_3));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lZero));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        h.instructions.add(new InsnNode(Opcodes.I2F));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new InsnNode(Opcodes.ICONST_3));
        h.instructions.add(new InsnNode(Opcodes.ISUB));
        h.instructions.add(new InsnNode(Opcodes.I2F));
        h.instructions.add(new InsnNode(Opcodes.FDIV));
        h.instructions.add(new InsnNode(Opcodes.FRETURN));
        h.instructions.add(lZero);
        h.instructions.add(fNew(new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        h.instructions.add(new InsnNode(Opcodes.FCONST_0));
        h.instructions.add(new InsnNode(Opcodes.FRETURN));
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // 5. ScrollForgeScreen$SpellCardInfo.trimText: guard empty splitLines
    static byte[] patchScrollCardInfo(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, "oalgo$firstOrEmpty")) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "trimText", "(Lnet/minecraft/client/gui/Font;Lnet/minecraft/network/chat/Component;I)Lnet/minecraft/network/chat/FormattedText;");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("get")
                && isIconst(prevReal(mi), 0)) {
                mn.instructions.remove(prevReal(mi));
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$firstOrEmpty";
                mi.desc = "(Ljava/util/List;)Ljava/lang/Object;";
                mi.itf = false;
                fixed++;
                break;
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 List.get(0) in SpellCardInfo.trimText");
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$firstOrEmpty", "(Ljava/util/List;)Ljava/lang/Object;", null, null);
        LabelNode lEmpty = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lEmpty);
        h.instructions.add(fNew(new Object[]{"java/util/List"}, new Object[]{}));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/network/chat/FormattedText", "EMPTY", "Lnet/minecraft/network/chat/FormattedText;"));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // 6. InscriptionTableScreen.onSpellBookSlotChanged: null-check ISpellContainer.get
    static byte[] patchInscriptionTableScreen(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "onSpellBookSlotChanged", "()V");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.endsWith("ISpellContainer") && mi.name.equals("getMaxSpellCount")) {
                AbstractInsnNode load2 = prevReal(mi);
                // Jump to resetSelectedSpell branch (bci 62 -> find second resetSelectedSpell call)
                LabelNode lReset = null;
                for (AbstractInsnNode f = mi.getNext(); f != null; f = f.getNext()) {
                    if (f instanceof LabelNode ln && nextReal(ln) instanceof VarInsnNode vv && vv.var == 0
                        && nextReal(nextReal(ln)) instanceof MethodInsnNode rm && rm.name.equals("resetSelectedSpell")) {
                        lReset = ln;
                    }
                }
                if (lReset == null) throw new IllegalStateException("No reset label in InscriptionTableScreen.onSpellBookSlotChanged");
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 2));
                g.add(new JumpInsnNode(Opcodes.IFNULL, lReset));
                mn.instructions.insertBefore(load2, g);
                fixed++;
                break;
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 getMaxSpellCount in InscriptionTableScreen.onSpellBookSlotChanged");
        addMarker(cn);
        return emitVerified(cn);
    }

    // 7. SpellBarOverlay$Anchor: TopRight(0, 1) -> TopRight(1, 0)
    static byte[] patchSpellBarAnchor(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "<clinit>", "()V");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "TopRight".equals(ldc.cst)) {
                AbstractInsnNode ord = nextReal(ldc);
                AbstractInsnNode ax = nextReal(ord);
                AbstractInsnNode ay = nextReal(ax);
                if (isIconst(ax, 0) && isIconst(ay, 1)) {
                    mn.instructions.set(ax, new InsnNode(Opcodes.ICONST_1));
                    mn.instructions.set(ay, new InsnNode(Opcodes.ICONST_0));
                    fixed++;
                    break;
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected TopRight(0,1) in SpellBarOverlay$Anchor");
        addMarker(cn);
        return emitVerified(cn);
    }

    // 8. TeleportationAmuletItem.lambda$handleCurse$0: use findCurio(id, index)
    static byte[] patchTeleportAmulet(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, "oalgo$getCurioStack")) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "lambda$handleCurse$0",
            "(Ltop/theillusivec4/curios/api/SlotContext;Lnet/minecraft/world/item/ItemStack;Ltop/theillusivec4/curios/api/type/capability/ICuriosItemHandler;)V");
        int fixed = 0;
        AbstractInsnNode start = mn.instructions.getFirst();
        while (start instanceof LabelNode || start instanceof LineNumberNode || start instanceof FrameNode) start = start.getNext();
        AbstractInsnNode end = null;
        for (AbstractInsnNode n = start; n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 5) { end = n; break; }
        }
        if (end == null) throw new IllegalStateException("Expected astore 5 in TeleportationAmuletItem.lambda$handleCurse$0");
        AbstractInsnNode cur = start;
        while (cur != end) { AbstractInsnNode nx = cur.getNext(); mn.instructions.remove(cur); cur = nx; }
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 3));
        call.add(new VarInsnNode(Opcodes.ALOAD, 1));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getCurioStack",
            "(Ltop/theillusivec4/curios/api/type/capability/ICuriosItemHandler;Ltop/theillusivec4/curios/api/SlotContext;)Lnet/minecraft/world/item/ItemStack;", false));
        mn.instructions.insertBefore(end, call);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn && fn.local != null && fn.local.size() >= 5
                && "net/neoforged/neoforge/transfer/ResourceHandler".equals(fn.local.get(4))) {
                fn.local.set(4, Opcodes.TOP);
            }
        }
        fixed++;
        if (fixed != 1) throw new IllegalStateException("TeleportationAmuletItem patch failed");

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getCurioStack",
            "(Ltop/theillusivec4/curios/api/type/capability/ICuriosItemHandler;Ltop/theillusivec4/curios/api/SlotContext;)Lnet/minecraft/world/item/ItemStack;",
            null, null);
        LabelNode lEmpty = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "top/theillusivec4/curios/api/SlotContext", "identifier", "()Ljava/lang/String;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "top/theillusivec4/curios/api/SlotContext", "index", "()I", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler", "findCurio",
            "(Ljava/lang/String;I)Ljava/util/Optional;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "top/theillusivec4/curios/api/SlotResult"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "top/theillusivec4/curios/api/SlotResult", "stack", "()Lnet/minecraft/world/item/ItemStack;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lEmpty);
        h.instructions.add(fNew(new Object[]{"top/theillusivec4/curios/api/type/capability/ICuriosItemHandler", "top/theillusivec4/curios/api/SlotContext", "java/util/Optional"}, new Object[]{}));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // 9. ClientMagicData.resetClientCastState: null-check Minecraft.getInstance().player
    static byte[] patchClientMagicData(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "resetClientCastState", "(Ljava/util/UUID;)V");
        LabelNode lOk = new LabelNode();
        InsnList g = new InsnList();
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        g.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(lOk);
        g.add(fNew(new Object[]{"java/util/UUID"}, new Object[]{}));
        mn.instructions.insert(g);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 10. AquiferHelper: thread-safe volatile immutable snapshot in getOrCacheStructures + safe clearCache
    static boolean clearCacheNeedsPatch(MethodNode clr) {
        for (AbstractInsnNode n = clr.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Set") && mi.name.equals("clear")) {
                return true;
            }
        }
        return false;
    }

    static void rewriteAquiferClearCache(ClassNode cn, MethodNode clr) {
        clr.instructions.clear();
        clr.tryCatchBlocks.clear();
        clr.localVariables = null;
        LabelNode t0 = new LabelNode(), t1 = new LabelNode(), th = new LabelNode(), tEnd = new LabelNode();
        clr.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "structuresToTrack", "Ljava/util/Set;"));
        clr.instructions.add(new InsnNode(Opcodes.DUP));
        clr.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        clr.instructions.add(new InsnNode(Opcodes.MONITORENTER));
        clr.instructions.add(t0);
        clr.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Set", "of", "()Ljava/util/Set;", true));
        clr.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "structuresInterruptingAquifers", "Ljava/util/Set;"));
        clr.instructions.add(new InsnNode(Opcodes.ICONST_0));
        clr.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "cached", "Z"));
        clr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        clr.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
        clr.instructions.add(t1);
        clr.instructions.add(new JumpInsnNode(Opcodes.GOTO, tEnd));
        clr.instructions.add(th);
        clr.instructions.add(fNew(new Object[]{
            "net/neoforged/neoforge/event/server/ServerStoppedEvent", "java/lang/Object"
        }, new Object[]{"java/lang/Throwable"}));
        clr.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        clr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        clr.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
        clr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        clr.instructions.add(new InsnNode(Opcodes.ATHROW));
        clr.instructions.add(tEnd);
        clr.instructions.add(fNew(new Object[]{
            "net/neoforged/neoforge/event/server/ServerStoppedEvent", "java/lang/Object"
        }, new Object[]{}));
        clr.instructions.add(new InsnNode(Opcodes.RETURN));
        clr.tryCatchBlocks.add(new TryCatchBlockNode(t0, t1, th, null));
        clr.tryCatchBlocks.add(new TryCatchBlockNode(th, tEnd, th, null));
    }

    static byte[] patchAquiferHelper(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode clr = findMethod(cn, "clearCache", "(Lnet/neoforged/neoforge/event/server/ServerStoppedEvent;)V");
        if (hasField(cn, F_S15)) {
            if (!clearCacheNeedsPatch(clr)) return null;
            if (checkOnly) return new byte[0];
            rewriteAquiferClearCache(cn, clr);
            return emitVerified(cn);
        }
        if (checkOnly) return new byte[0];
        for (FieldNode f : cn.fields) {
            if (f.name.equals("structuresInterruptingAquifers")) {
                f.access = (f.access & ~Opcodes.ACC_FINAL) | Opcodes.ACC_VOLATILE;
            } else if (f.name.equals("cached")) {
                f.access |= Opcodes.ACC_VOLATILE;
            }
        }
        MethodNode mn = findMethod(cn, "getOrCacheStructures", "(Lnet/minecraft/world/level/StructureManager;)Ljava/util/Set;");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lDone = new LabelNode(), lRet = new LabelNode(), lLoop = new LabelNode(), lNext = new LabelNode();
        LabelNode t0 = new LabelNode(), t1 = new LabelNode(), th = new LabelNode(), tEnd = new LabelNode();
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "cached", "Z"));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "structuresToTrack", "Ljava/util/Set;"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new InsnNode(Opcodes.MONITORENTER));
        mn.instructions.add(t0);
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "cached", "Z"));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lDone));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/StructureManager", "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries", "STRUCTURE", "Lnet/minecraft/resources/ResourceKey;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/RegistryAccess", "lookupOrThrow", "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/core/Registry;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "structuresToTrack", "Ljava/util/Set;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mn.instructions.add(lLoop);
        mn.instructions.add(fNew(new Object[]{"net/minecraft/world/level/StructureManager", "java/lang/Object", "net/minecraft/core/Registry", "java/util/HashSet", "java/util/Iterator"}, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        LabelNode lPub = new LabelNode();
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lPub));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/Identifier"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry", "getValue", "(Lnet/minecraft/resources/Identifier;)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/levelgen/structure/Structure"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "add", "(Ljava/lang/Object;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(lNext);
        mn.instructions.add(fNew(new Object[]{"net/minecraft/world/level/StructureManager", "java/lang/Object", "net/minecraft/core/Registry", "java/util/HashSet", "java/util/Iterator"}, new Object[]{}));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        mn.instructions.add(lPub);
        mn.instructions.add(fNew(new Object[]{"net/minecraft/world/level/StructureManager", "java/lang/Object", "net/minecraft/core/Registry", "java/util/HashSet", "java/util/Iterator"}, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Set", "copyOf", "(Ljava/util/Collection;)Ljava/util/Set;", true));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "structuresInterruptingAquifers", "Ljava/util/Set;"));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "cached", "Z"));
        mn.instructions.add(lDone);
        mn.instructions.add(fNew(new Object[]{"net/minecraft/world/level/StructureManager", "java/lang/Object"}, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
        mn.instructions.add(t1);
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lRet));
        mn.instructions.add(th);
        mn.instructions.add(fNew(new Object[]{"net/minecraft/world/level/StructureManager", "java/lang/Object"}, new Object[]{"java/lang/Throwable"}));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new InsnNode(Opcodes.ATHROW));
        mn.instructions.add(tEnd);
        mn.tryCatchBlocks.add(new TryCatchBlockNode(t0, t1, th, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(th, tEnd, th, null));
        mn.instructions.add(lRet);
        mn.instructions.add(fNew(new Object[]{"net/minecraft/world/level/StructureManager"}, new Object[]{}));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "structuresInterruptingAquifers", "Ljava/util/Set;"));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        rewriteAquiferClearCache(cn, clr);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 11. PortalManager: null-check removedPortalData + Objects.equals in lambda$tryCancelRecast$0
    static byte[] patchPortalManager(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];

        MethodNode kill = findMethod(cn, "killPortal", "(Ljava/util/UUID;Ljava/util/UUID;)V");
        int nullFixed = 0;
        for (AbstractInsnNode n = kill.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getConnectedPortalPos")) {
                AbstractInsnNode al1 = prevReal(mi);
                AbstractInsnNode al3 = prevReal(al1);
                // Jump target is cooldownLookup.remove(connectedPortalUUID) right after ifPresent
                LabelNode lSkip = null;
                for (AbstractInsnNode f = mi.getNext(); f != null; f = f.getNext()) {
                    if (f instanceof MethodInsnNode fm && fm.name.equals("ifPresent")) {
                        AbstractInsnNode nx = nextReal(f);
                        for (AbstractInsnNode lb = f.getNext(); lb != nx; lb = lb.getNext()) {
                            if (lb instanceof LabelNode ln) { lSkip = ln; break; }
                        }
                        if (lSkip == null) {
                            lSkip = new LabelNode();
                            kill.instructions.insertBefore(nx, lSkip);
                        }
                        boolean hasFrame = false;
                        for (AbstractInsnNode chk = lSkip.getNext(); chk != null && chk != nx; chk = chk.getNext()) {
                            if (chk instanceof FrameNode) { hasFrame = true; break; }
                        }
                        if (!hasFrame) {
                            kill.instructions.insert(lSkip, fNew(new Object[]{cn.name, "java/util/UUID", "java/util/UUID",
                                "io/redspace/ironsspellbooks/entity/spells/portal/PortalData", "java/util/UUID"}, new Object[]{}));
                        }
                        break;
                    }
                }
                if (lSkip == null) throw new IllegalStateException("No skip label in PortalManager.killPortal");
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 3));
                g.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
                kill.instructions.insertBefore(al3, g);
                nullFixed++;
                break;
            }
        }
        if (nullFixed != 1) throw new IllegalStateException("Expected 1 getConnectedPortalPos in PortalManager.killPortal");

        MethodNode lam = findMethod(cn, "lambda$tryCancelRecast$0", "(Ljava/util/UUID;Ljava/util/UUID;Lnet/minecraft/server/level/ServerLevel;)V");
        int eqFixed = 0;
        for (AbstractInsnNode n = lam.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && (ji.getOpcode() == Opcodes.IF_ACMPNE || ji.getOpcode() == Opcodes.IF_ACMPEQ)) {
                lam.instructions.insertBefore(ji, new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals",
                    "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
                ji.setOpcode(ji.getOpcode() == Opcodes.IF_ACMPNE ? Opcodes.IFEQ : Opcodes.IFNE);
                eqFixed++;
            }
        }
        if (eqFixed < 1) throw new IllegalStateException("Expected UUID == comparison in PortalManager.lambda$tryCancelRecast$0");
        addMarker(cn);
        return emitVerified(cn);
    }

    // 12. PocketDimensionSpell.onCast: move maybeGeneratePocketRoom after `if (pocketLevel != null)`
    static byte[] patchPocketDimSpell(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "onCast",
            "(Lnet/minecraft/world/level/Level;ILnet/minecraft/world/entity/LivingEntity;Lio/redspace/ironsspellbooks/api/spells/CastSource;Lio/redspace/ironsspellbooks/api/magic/MagicData;)V");
        AbstractInsnNode mCall = null, mInst = null, mPlayer = null, mPop = null, mNullCheck = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("maybeGeneratePocketRoom")) {
                mCall = mi;
                mPlayer = prevReal(mi);
                mInst = prevReal(mPlayer);
                mPop = nextReal(mi);
            } else if (mCall != null && n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL
                && prevReal(ji) instanceof VarInsnNode vi && vi.var == 9) {
                mNullCheck = ji;
                break;
            }
        }
        if (mCall == null || mNullCheck == null) throw new IllegalStateException("PocketDimensionSpell.onCast pattern missing");
        mn.instructions.remove(mInst);
        mn.instructions.remove(mPlayer);
        mn.instructions.remove(mCall);
        mn.instructions.remove(mPop);
        InsnList moved = new InsnList();
        moved.add(mInst);
        moved.add(mPlayer);
        moved.add(mCall);
        moved.add(mPop);
        mn.instructions.insert(mNullCheck, moved);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 14. LootBagItem.use: getMainHandItem() -> getItemInHand(usedHand)
    static byte[] patchLootBag(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "use",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/InteractionResult;");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/entity/player/Player")
                && mi.name.equals("getMainHandItem")) {
                mn.instructions.insertBefore(mi, new VarInsnNode(Opcodes.ALOAD, 3));
                mi.name = "getItemInHand";
                mi.desc = "(Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/item/ItemStack;";
                fixed++;
                break;
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 getMainHandItem in LootBagItem.use");
        addMarker(cn);
        return emitVerified(cn);
    }

    // 15. AcesSpellUtilsServerEvents: manaSteal sync target, hungerSteal targetFood, spellResPenetration div/0
    static byte[] patchAsuEvents(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];

        // manaStealEvent: send SyncManaPacket(aload 13) to victim ServerPlayer (local 12) instead of attacker (local 5)
        MethodNode mana = findMethod(cn, "manaStealEvent", "(Lnet/neoforged/neoforge/event/entity/living/LivingDamageEvent$Post;)V");
        int manaFixed = 0;
        for (AbstractInsnNode n = mana.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("io/redspace/ironsspellbooks/network/SyncManaPacket")
                && mi.name.equals("<init>")) {
                AbstractInsnNode arg = prevReal(mi);
                if (arg instanceof VarInsnNode va && va.var == 13) {
                    AbstractInsnNode dup = prevReal(va);
                    AbstractInsnNode nw = prevReal(dup);
                    AbstractInsnNode targetPlayer = prevReal(nw);
                    if (targetPlayer instanceof VarInsnNode vp && vp.var == 5) {
                        vp.var = 12;
                        manaFixed++;
                        break;
                    }
                }
            }
        }
        if (manaFixed != 1) throw new IllegalStateException("Expected 1 victim SyncManaPacket in manaStealEvent, got " + manaFixed);

        // hungerStealEvent: read targetFood (var 13) instead of playerFood (var 9) for the second getFoodLevel()
        MethodNode hunger = findMethod(cn, "hungerStealEvent", "(Lnet/neoforged/neoforge/event/entity/living/LivingDamageEvent$Pre;)V");
        int glSeen = 0, hungerFixed = 0;
        for (AbstractInsnNode n = hunger.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getFoodLevel")) {
                glSeen++;
                if (glSeen == 2 && prevReal(mi) instanceof VarInsnNode vp && vp.var == 9) {
                    vp.var = 13;
                    hungerFixed++;
                    break;
                }
            }
        }
        if (hungerFixed != 1) throw new IllegalStateException("Expected 2nd getFoodLevel on var 9 in hungerStealEvent");

        // spellResPenetrationEvent: guard baseResist <= 0 before fdiv
        MethodNode pen = findMethod(cn, "spellResPenetrationEvent", "(Lio/redspace/ironsspellbooks/api/events/SpellDamageEvent;)V");
        int penFixed = 0;
        for (AbstractInsnNode n = pen.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.FDIV) {
                AbstractInsnNode divisor = prevReal(n);
                if (divisor instanceof VarInsnNode vd && vd.getOpcode() == Opcodes.FLOAD) {
                    int divVar = vd.var;
                    mnInsertSafeDiv(pen, divisor, divVar);
                    penFixed++;
                    break;
                }
            }
        }
        if (penFixed != 1) throw new IllegalStateException("Expected 1 fdiv in spellResPenetrationEvent");
        addMarker(cn);
        return emitVerified(cn);
    }

    static void mnInsertSafeDiv(MethodNode mn, AbstractInsnNode loadDiv, int divVar) {
        // Insert before `fmul` preceding `fload divVar; fdiv` -> actually just clamp divisor to max(div, 1e-4F) on stack!
        InsnList clamp = new InsnList();
        clamp.add(new LdcInsnNode(0.0001f));
        clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(FF)F", false));
        mn.instructions.insert(loadDiv, clamp);
    }

    // 16. AbstractDomainEntity.canTarget: compare tame.getOwner() and proj.getOwner() to this.getOwner()
    static byte[] patchAbstractDomain(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "canTarget", "(Lnet/minecraft/world/entity/Entity;)Z");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nx = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Objects") && mi.name.equals("equals")) {
                AbstractInsnNode p1 = prevReal(mi);
                if (p1 instanceof MethodInsnNode pm && pm.owner.equals("net/minecraft/world/entity/TamableAnimal") && pm.name.equals("getOwner")) {
                    // Replace `aload 1; checkcast TamableAnimal; invokevirtual getOwner` with `aload 0; invokevirtual getOwner`
                    AbstractInsnNode cc = prevReal(pm);
                    AbstractInsnNode al1 = prevReal(cc);
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getOwner", "()Lnet/minecraft/world/entity/Entity;", false));
                    mn.instructions.insertBefore(al1, rep);
                    mn.instructions.remove(al1); mn.instructions.remove(cc); mn.instructions.remove(pm);
                    fixed++;
                } else if (p1 instanceof VarInsnNode vp && vp.var == 1
                    && prevReal(vp) instanceof MethodInsnNode pm2 && pm2.owner.equals("net/minecraft/world/entity/projectile/Projectile") && pm2.name.equals("getOwner")) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getOwner", "()Lnet/minecraft/world/entity/Entity;", false));
                    mn.instructions.insertBefore(vp, rep);
                    mn.instructions.remove(vp);
                    fixed++;
                }
            }
            n = nx;
        }
        if (fixed != 2) throw new IllegalStateException("Expected 2 self-owner checks in AbstractDomainEntity.canTarget, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 17. cataclysm_spellbooks ServerEvents.onLivingTickEvent: stop exponential 1.1^t speed explosion
    static byte[] patchCataclysmServerEvents(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, "oalgo$abyssalSpeed")) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "onLivingTickEvent", "(Lnet/neoforged/neoforge/event/tick/EntityTickEvent$Pre;)V");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/entity/LivingEntity")
                && mi.name.equals("setSpeed") && prevReal(mi) instanceof VarInsnNode vf && vf.var == 8) {
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 3));
                rep.add(new VarInsnNode(Opcodes.ILOAD, 4));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$abyssalSpeed",
                    "(Lnet/minecraft/world/entity/LivingEntity;I)F", false));
                mn.instructions.insertBefore(vf, rep);
                mn.instructions.remove(vf);
                fixed++;
                break;
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 setSpeed(f8) in cataclysm ServerEvents.onLivingTickEvent");
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$abyssalSpeed", "(Lnet/minecraft/world/entity/LivingEntity;I)F", null, null);
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/ai/attributes/Attributes", "MOVEMENT_SPEED", "Lnet/minecraft/core/Holder;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "getAttributeValue", "(Lnet/minecraft/core/Holder;)D", false));
        h.instructions.add(new InsnNode(Opcodes.D2F));
        h.instructions.add(new InsnNode(Opcodes.FCONST_1));
        h.instructions.add(new LdcInsnNode(0.1f));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new InsnNode(Opcodes.I2F));
        h.instructions.add(new InsnNode(Opcodes.FMUL));
        h.instructions.add(new InsnNode(Opcodes.FADD));
        h.instructions.add(new InsnNode(Opcodes.FMUL));
        h.instructions.add(new InsnNode(Opcodes.FRETURN));
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // 18. AbyssalSlashSpell.spawnParticles: guard instanceof ServerLevel
    static byte[] patchAbyssalSlash(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "spawnParticles", "(Lnet/minecraft/world/entity/LivingEntity;)V");
        LabelNode lOk = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 1));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "level", "()Lnet/minecraft/world/level/Level;", false));
        g.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
        g.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(lOk);
        g.add(fNew(new Object[]{cn.name, "net/minecraft/world/entity/LivingEntity"}, new Object[]{}));
        mn.instructions.insert(g);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 19. TectonicTrembleSpell.doKnockback: diffX / diffZ -> diffX / power
    static byte[] patchTectonicTremble(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "doKnockback", "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/entity/LivingEntity;DD)V");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.DDIV
                && prevReal(n) instanceof VarInsnNode d9 && d9.getOpcode() == Opcodes.DLOAD && d9.var == 9
                && prevReal(d9) instanceof VarInsnNode d7 && d7.getOpcode() == Opcodes.DLOAD && d7.var == 7) {
                d9.var = 11;
                fixed++;
                break;
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 diffX/diffZ in TectonicTrembleSpell.doKnockback");
        addMarker(cn);
        return emitVerified(cn);
    }

    // 20. HellishBladeProjectile: null-check getItemBlockingWith + guard onHit EarthquakeAoe
    static byte[] patchHellishBlade(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, "oalgo$nonNullStack")) return null;
        if (checkOnly) return new byte[0];

        int blockFixed = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("getItemBlockingWith")) {
                    mn.instructions.insert(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$nonNullStack",
                        "(Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/ItemStack;", false));
                    blockFixed++;
                }
            }
        }
        if (blockFixed != 1) throw new IllegalStateException("Expected 1 getItemBlockingWith in HellishBladeProjectile");

        MethodNode hit = findMethod(cn, "onHit", "(Lnet/minecraft/world/phys/HitResult;)V");
        int aoeFixed = 0;
        for (AbstractInsnNode n = hit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.endsWith("EarthquakeAoe")) {
                LabelNode lServer = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()Lnet/minecraft/world/level/Level;", false));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
                g.add(new JumpInsnNode(Opcodes.IFEQ, lServer));
                g.add(new InsnNode(Opcodes.RETURN));
                g.add(lServer);
                g.add(fNew(new Object[]{cn.name, "net/minecraft/world/phys/HitResult"}, new Object[]{}));
                hit.instructions.insertBefore(ti, g);
                aoeFixed++;
            } else if (n instanceof MethodInsnNode mi && mi.owner.endsWith("EarthquakeAoe") && mi.name.equals("setOwner")) {
                hit.instructions.insertBefore(mi, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getOwner", "()Lnet/minecraft/world/entity/Entity;", false));
                aoeFixed++;
            }
        }
        if (aoeFixed != 2) throw new IllegalStateException("HellishBladeProjectile onHit mismatch: " + aoeFixed);

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$nonNullStack", "(Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/ItemStack;", null, null);
        LabelNode lOk = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lOk);
        h.instructions.add(fNew(new Object[]{"net/minecraft/world/item/ItemStack"}, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // 21. OalgoReflectCache.invoke: fix invokeExact desc to (Object,[Ljava/lang/Object;)Object
    static byte[] patchOalgoReflect(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "invoke", "(Ljava/lang/reflect/Method;Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/invoke/MethodHandle")
                && mi.name.equals("invokeExact") && mi.desc.equals("(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;")) {
                mi.desc = "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;";
                for (AbstractInsnNode b = mi.getPrevious(); b != null; b = b.getPrevious()) {
                    if (b instanceof FrameNode fn && fn.stack != null && fn.stack.size() >= 3
                        && "java/lang/Object".equals(fn.stack.get(2))) {
                        fn.stack.set(2, "[Ljava/lang/Object;");
                        break;
                    }
                }
                fixed++;
                break;
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected invokeExact(Object,Object)Object in OalgoReflectCache.invoke");
        addMarker(cn);
        return emitVerified(cn);
    }

    // 22. AudioDevicesScreen.mouseClicked: SDL3 button 0 -> 1
    static byte[] patchAudioDevices(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("button")
                && nextReal(mi) instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                mn.instructions.insert(mi, new InsnNode(Opcodes.ICONST_1));
                ji.setOpcode(Opcodes.IF_ICMPNE);
                fixed++;
                break;
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected button() != 0 in AudioDevicesScreen.mouseClicked");
        addMarker(cn);
        return emitVerified(cn);
    }

    // 23. NeonCycle.mouseClicked: SDL3 right button 1 -> 3
    static byte[] patchNeonCycle(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("button")
                && isIconst(nextReal(mi), 1)) {
                mn.instructions.set(nextReal(mi), new InsnNode(Opcodes.ICONST_3));
                fixed++;
                break;
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected button() == 1 in NeonCycle.mouseClicked");
        addMarker(cn);
        return emitVerified(cn);
    }

    // 24. AbstractStatueBlock.setPlacedBy: setBlock flag 3 -> 18
    static byte[] patchAbstractStatue(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "setPlacedBy",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/item/ItemStack;)V");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("setBlock") && isIconst(prevReal(mi), 3)) {
                mn.instructions.set(prevReal(mi), new IntInsnNode(Opcodes.BIPUSH, 18));
                fixed++;
                break;
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 setBlock(..., 3) in AbstractStatueBlock.setPlacedBy");
        addMarker(cn);
        return emitVerified(cn);
    }

    // 25. TransmogTableMenu: pack -(c + 1), unpack -(r + 1)
    static byte[] patchTransmogMenu(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode pack = findMethod(cn, "packTransmogRequest", "(I)I");
        int pf = 0, uf = 0;
        for (AbstractInsnNode n = pack.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.INEG) {
                InsnList add1 = new InsnList();
                add1.add(new InsnNode(Opcodes.ICONST_1));
                add1.add(new InsnNode(Opcodes.IADD));
                pack.instructions.insertBefore(n, add1);
                pf++;
                break;
            }
        }
        MethodNode unpack = findMethod(cn, "unpackTransmogColorFromRequest", "(I)I");
        for (AbstractInsnNode n = unpack.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.INEG) {
                InsnList add1 = new InsnList();
                add1.add(new InsnNode(Opcodes.ICONST_1));
                add1.add(new InsnNode(Opcodes.IADD));
                unpack.instructions.insertBefore(n, add1);
                uf++;
                break;
            }
        }
        if (pf != 1 || uf != 1) throw new IllegalStateException("TransmogTableMenu mismatch: p=" + pf + " u=" + uf);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 26. SelectStatuePosePacket.lambda$handle$0: guard isLoaded & distanceToSqr <= 64.0
    static byte[] patchStatuePosePacket(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, "oalgo$canEdit")) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "lambda$handle$0",
            "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;Lio/redspace/ironslib/internal/network/packet/SelectStatuePosePacket;)V");
        LabelNode lOk = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new VarInsnNode(Opcodes.ALOAD, 1));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "blockPos", "Lnet/minecraft/core/BlockPos;"));
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$canEdit",
            "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;Lnet/minecraft/core/BlockPos;)Z", false));
        g.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(lOk);
        g.add(fNew(new Object[]{"net/neoforged/neoforge/network/handling/IPayloadContext", cn.name}, new Object[]{}));
        mn.instructions.insert(g);

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$canEdit", "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;Lnet/minecraft/core/BlockPos;)Z", null, null);
        LabelNode lFalse = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/network/handling/IPayloadContext", "player", "()Lnet/minecraft/world/entity/player/Player;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "level", "()Lnet/minecraft/world/level/Level;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/phys/Vec3", "atCenterOf", "(Lnet/minecraft/core/Vec3i;)Lnet/minecraft/world/phys/Vec3;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "distanceToSqr", "(Lnet/minecraft/world/phys/Vec3;)D", false));
        h.instructions.add(new LdcInsnNode(64.0d));
        h.instructions.add(new InsnNode(Opcodes.DCMPG));
        h.instructions.add(new JumpInsnNode(Opcodes.IFGT, lFalse));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lFalse);
        h.instructions.add(fNew(new Object[]{"net/neoforged/neoforge/network/handling/IPayloadContext", "net/minecraft/core/BlockPos", "net/minecraft/world/entity/player/Player"}, new Object[]{}));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // 27. ironslib Color.alpha: ISHR -> IUSHR
    static byte[] patchIronsLibColor(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        int fixed = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("alpha")) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.ISHR) {
                        mn.instructions.set(n, new InsnNode(Opcodes.IUSHR));
                        fixed++;
                    }
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 ISHR in ironslib Color.alpha, got " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 28. DieRoll & DieRollInteger: bounded loop + correct math
    static byte[] patchDieRoll(byte[] data, boolean integer, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "get", "()D");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lLoop = new LabelNode(), lEnd = new LabelNode();
        // count = Math.min(Math.max(0, (int) Math.floor(getArg(0))), 1024);
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getArg", "(I)D", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "floor", "(D)D", false));
        mn.instructions.add(new InsnNode(Opcodes.D2I));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        mn.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 1024));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getArg", "(I)D", false));
        mn.instructions.add(new VarInsnNode(Opcodes.DSTORE, 2)); // lo
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getArg", "(I)D", false));
        mn.instructions.add(new VarInsnNode(Opcodes.DSTORE, 4)); // hi
        mn.instructions.add(new InsnNode(Opcodes.DCONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.DSTORE, 6)); // total
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 8)); // i
        mn.instructions.add(lLoop);
        mn.instructions.add(fNew(new Object[]{cn.name, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER}, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "random", "()D", false));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.DSUB));
        if (integer) {
            mn.instructions.add(new InsnNode(Opcodes.DCONST_1));
            mn.instructions.add(new InsnNode(Opcodes.DADD));
        }
        mn.instructions.add(new InsnNode(Opcodes.DMUL));
        mn.instructions.add(new InsnNode(Opcodes.DADD));
        if (integer) {
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "floor", "(D)D", false));
        }
        mn.instructions.add(new InsnNode(Opcodes.DADD));
        mn.instructions.add(new VarInsnNode(Opcodes.DSTORE, 6));
        mn.instructions.add(new IincInsnNode(8, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        mn.instructions.add(lEnd);
        mn.instructions.add(fNew(new Object[]{cn.name, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER}, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 6));
        mn.instructions.add(new InsnNode(Opcodes.DRETURN));
        addMarker(cn);
        return emitVerified(cn);
    }

    // 29. CharValue$Adapter.encodeToBuffer: Character.charValue() instead of Integer.intValue()
    static byte[] patchCharValue(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "encodeToBuffer", "(Lmod/azure/azurelib/config/value/ConfigValue;Lnet/minecraft/network/FriendlyByteBuf;)V");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals("java/lang/Integer")) {
                ti.desc = "java/lang/Character";
                fixed++;
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Integer") && mi.name.equals("intValue")) {
                mi.owner = "java/lang/Character";
                mi.name = "charValue";
                mi.desc = "()C";
                fixed++;
            }
        }
        if (fixed != 2) throw new IllegalStateException("CharValue$Adapter mismatch: " + fixed);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 30. AzListStreamCodec: writeByte/readByte -> writeVarInt/readVarInt
    static byte[] patchAzListCodec(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        int wf = 0, rf = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/network/FriendlyByteBuf")) {
                    if (mi.name.equals("writeByte") && mi.desc.equals("(I)Lnet/minecraft/network/FriendlyByteBuf;")) {
                        mi.name = "writeVarInt";
                        wf++;
                    } else if (mi.name.equals("readByte") && mi.desc.equals("()B")) {
                        mi.name = "readVarInt";
                        mi.desc = "()I";
                        rf++;
                    }
                }
            }
        }
        if (wf != 1 || rf != 1) throw new IllegalStateException("AzListStreamCodec mismatch: w=" + wf + " r=" + rf);
        addMarker(cn);
        return emitVerified(cn);
    }

    // 31. GsonFormat.readFile: rethrow ConfigReadException directly instead of wrapping in RuntimeException
    static byte[] patchGsonFormat(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "readFile", "(Ljava/io/File;)V");
        if (!mn.exceptions.contains("mod/azure/azurelib/config/exception/ConfigReadException")) {
            mn.exceptions.add("mod/azure/azurelib/config/exception/ConfigReadException");
        }
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nx = n.getNext();
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/lang/RuntimeException")) {
                AbstractInsnNode dup = nextReal(ti);
                AbstractInsnNode load = nextReal(dup);
                AbstractInsnNode init = nextReal(load);
                AbstractInsnNode athrow = nextReal(init);
                if (dup.getOpcode() == Opcodes.DUP && load instanceof VarInsnNode vl
                    && init instanceof MethodInsnNode mi && mi.name.equals("<init>") && athrow.getOpcode() == Opcodes.ATHROW) {
                    // Check if the load variable holds ConfigReadException (via catch handler type or athrow before it)
                    mn.instructions.remove(ti);
                    mn.instructions.remove(dup);
                    mn.instructions.remove(init);
                    fixed++;
                    nx = athrow.getNext();
                    break; // only first RuntimeException wrap (ConfigReadException)
                }
            }
            n = nx;
        }
        if (fixed != 1) throw new IllegalStateException("Expected RuntimeException wrap in GsonFormat.readFile");
        addMarker(cn);
        return emitVerified(cn);
    }

    // 33. ArmorFeatureRendererMixin.modifyArmorVisibility: guard state instanceof IPlayerAnimationState && isCameraEntity
    static byte[] patchPlayerAnimArmor(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, "oalgo$isCameraState")) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "modifyArmorVisibility",
            "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/EquipmentSlot;ILnet/minecraft/client/renderer/entity/state/HumanoidRenderState;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        LabelNode lOk = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 6));
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isCameraState",
            "(Lnet/minecraft/client/renderer/entity/state/HumanoidRenderState;)Z", false));
        g.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(lOk);
        g.add(fNew(new Object[]{
            cn.name,
            "com/mojang/blaze3d/vertex/PoseStack",
            "net/minecraft/client/renderer/SubmitNodeCollector",
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/world/entity/EquipmentSlot",
            Opcodes.INTEGER,
            "net/minecraft/client/renderer/entity/state/HumanoidRenderState",
            "org/spongepowered/asm/mixin/injection/callback/CallbackInfo"
        }, new Object[]{}));
        mn.instructions.insert(g);

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$isCameraState", "(Lnet/minecraft/client/renderer/entity/state/HumanoidRenderState;)Z", null, null);
        LabelNode lFalse = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "dev/kosmx/playerAnim/impl/IPlayerAnimationState"));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "dev/kosmx/playerAnim/impl/IPlayerAnimationState"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "dev/kosmx/playerAnim/impl/IPlayerAnimationState", "playerAnimator$isCameraEntity", "()Z", true));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lFalse);
        h.instructions.add(fNew(new Object[]{"net/minecraft/client/renderer/entity/state/HumanoidRenderState"}, new Object[]{}));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // 34. LivingEntityRendererMixin: guard (PlayerModel) this.model
    static byte[] patchPlayerAnimLivingRenderer(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        int fixed = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                    && ti.desc.equals("net/minecraft/client/model/player/PlayerModel")) {
                    LabelNode lOk = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new InsnNode(Opcodes.DUP));
                    g.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/client/model/player/PlayerModel"));
                    g.add(new JumpInsnNode(Opcodes.IFNE, lOk));
                    g.add(new InsnNode(Opcodes.POP));
                    g.add(new InsnNode(Opcodes.RETURN));
                    g.add(lOk);
                    g.add(fNew(new Object[]{cn.name, Opcodes.INTEGER}, new Object[]{"net/minecraft/client/model/EntityModel"}));
                    mn.instructions.insertBefore(ti, g);
                    fixed++;
                    break;
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 PlayerModel checkcast in LivingEntityRendererMixin");
        addMarker(cn);
        return emitVerified(cn);
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("--check");
        Path workDir = Path.of(args[1]);
        int pending = 0;
        for (int i = 2; i < args.length; i++) {
            String rel = args[i];
            Path in = workDir.resolve(rel);
            byte[] data = Files.readAllBytes(in);
            byte[] out = switch (rel) {
                case "io/redspace/ironsspellbooks/player/ClientRenderCache.class" -> patchClientRenderCache(data, checkOnly);
                case "io/redspace/ironsspellbooks/block/alchemist_cauldron/AlchemistCauldronTile.class" -> patchAlchemistCauldron(data, checkOnly);
                case "io/redspace/ironsspellbooks/block/scroll_forge/ScrollForgeTile.class" -> patchScrollForgeTile(data, checkOnly);
                case "io/redspace/ironsspellbooks/gui/scroll_forge/ScrollForgeScreen.class" -> patchScrollForgeScreen(data, checkOnly);
                case "io/redspace/ironsspellbooks/gui/scroll_forge/ScrollForgeScreen$SpellCardInfo.class" -> patchScrollCardInfo(data, checkOnly);
                case "io/redspace/ironsspellbooks/gui/inscription_table/InscriptionTableScreen.class" -> patchInscriptionTableScreen(data, checkOnly);
                case "io/redspace/ironsspellbooks/gui/overlays/SpellBarOverlay$Anchor.class" -> patchSpellBarAnchor(data, checkOnly);
                case "io/redspace/ironsspellbooks/item/curios/TeleportationAmuletItem.class" -> patchTeleportAmulet(data, checkOnly);
                case "io/redspace/ironsspellbooks/player/ClientMagicData.class" -> patchClientMagicData(data, checkOnly);
                case "io/redspace/ironsspellbooks/worldgen/AquiferHelper.class" -> patchAquiferHelper(data, checkOnly);
                case "io/redspace/ironsspellbooks/capabilities/magic/PortalManager.class" -> patchPortalManager(data, checkOnly);
                case "io/redspace/ironsspellbooks/spells/eldritch/PocketDimensionSpell.class" -> patchPocketDimSpell(data, checkOnly);
                case "net/acetheeldritchking/aces_spell_utils/items/custom/LootBagItem.class" -> patchLootBag(data, checkOnly);
                case "net/acetheeldritchking/aces_spell_utils/events/AcesSpellUtilsServerEvents.class" -> patchAsuEvents(data, checkOnly);
                case "net/acetheeldritchking/aces_spell_utils/entity/spells/AbstractDomainEntity.class" -> patchAbstractDomain(data, checkOnly);
                case "net/acetheeldritchking/cataclysm_spellbooks/events/ServerEvents.class" -> patchCataclysmServerEvents(data, checkOnly);
                case "net/acetheeldritchking/cataclysm_spellbooks/spells/abyssal/AbyssalSlashSpell.class" -> patchAbyssalSlash(data, checkOnly);
                case "net/acetheeldritchking/cataclysm_spellbooks/spells/fire/TectonicTrembleSpell.class" -> patchTectonicTremble(data, checkOnly);
                case "net/acetheeldritchking/cataclysm_spellbooks/entity/spells/hellish_blade/HellishBladeProjectile.class" -> patchHellishBlade(data, checkOnly);
                case "com/niko/voicespells/spells/OalgoReflectCache.class" -> patchOalgoReflect(data, checkOnly);
                case "com/niko/voicespells/client/AudioDevicesScreen.class" -> patchAudioDevices(data, checkOnly);
                case "com/niko/voicespells/client/NeonCycle.class" -> patchNeonCycle(data, checkOnly);
                case "io/redspace/ironslib/statue/block/statue_block/AbstractStatueBlock.class" -> patchAbstractStatue(data, checkOnly);
                case "io/redspace/ironslib/transmog/block/transmog_table/TransmogTableMenu.class" -> patchTransmogMenu(data, checkOnly);
                case "io/redspace/ironslib/internal/network/packet/SelectStatuePosePacket.class" -> patchStatuePosePacket(data, checkOnly);
                case "io/redspace/ironslib/util/Color.class" -> patchIronsLibColor(data, checkOnly);
                case "mod/azure/azurelib/core/math/functions/utility/DieRoll.class" -> patchDieRoll(data, false, checkOnly);
                case "mod/azure/azurelib/core/math/functions/utility/DieRollInteger.class" -> patchDieRoll(data, true, checkOnly);
                case "mod/azure/azurelib/config/value/CharValue$Adapter.class" -> patchCharValue(data, checkOnly);
                case "mod/azure/azurelib/util/codec/AzListStreamCodec.class" -> patchAzListCodec(data, checkOnly);
                case "mod/azure/azurelib/config/format/GsonFormat.class" -> patchGsonFormat(data, checkOnly);
                case "dev/kosmx/playerAnim/mixin/ArmorFeatureRendererMixin.class" -> patchPlayerAnimArmor(data, checkOnly);
                case "dev/kosmx/playerAnim/mixin/LivingEntityRendererMixin.class" -> patchPlayerAnimLivingRenderer(data, checkOnly);
                default -> throw new IllegalArgumentException("Unexpected class: " + rel);
            };
            if (out != null) {
                pending++;
                if (!checkOnly) Files.write(in, out);
            }
        }
        System.out.println("PENDING=" + pending);
    }
}
"""

# Minimal deterministic NBT patcher converting TAG_Compound spawnPos{X,Y,Z} -> TAG_List<TAG_Double>[X,Y,Z]
_SPAWN_POS_OLD_HEADER = b"\x0a\x00\x08spawnPos"
_SPAWN_POS_NEW_HEADER = b"\x09\x00\x08spawnPos\x06\x00\x00\x00\x03"


def _patch_spawn_pos_nbt(gz_bytes: bytes) -> bytes | None:
    raw = gzip.decompress(gz_bytes)
    idx = raw.find(_SPAWN_POS_OLD_HEADER)
    if idx < 0:
        return None
    # Verify exact layout: <0a 00 08 "spawnPos"> <06 00 01 "X" 8B> <06 00 01 "Y" 8B> <06 00 01 "Z" 8B> <00>
    pos = idx + len(_SPAWN_POS_OLD_HEADER)
    coords = []
    for axis in (b"X", b"Y", b"Z"):
        hdr = b"\x06\x00\x01" + axis
        if raw[pos : pos + 4] != hdr:
            raise RuntimeError(f"Unexpected spawnPos compound layout at {pos}: {raw[pos:pos+16]!r}")
        pos += 4
        coords.append(raw[pos : pos + 8])
        pos += 8
    if raw[pos : pos + 1] != b"\x00":
        raise RuntimeError(f"Missing TAG_End after spawnPos compound at {pos}")
    pos += 1
    patched = raw[:idx] + _SPAWN_POS_NEW_HEADER + b"".join(coords) + raw[pos:]
    return gzip.compress(patched, mtime=0)


def _patch_azure_lang(raw: bytes) -> bytes | None:
    lines = raw.decode("utf-8").splitlines(keepends=True)
    seen: set[str] = set()
    out: list[str] = []
    changed = False
    for line in lines:
        stripped = line.lstrip()
        if stripped.startswith('"') and '":' in stripped:
            key = stripped.split('":', 1)[0][1:]
            if key in ("config.azurelib.option.disableOptifineWarning", "label.azurelib.open_mods_folder"):
                if key in seen:
                    changed = True
                    continue
                seen.add(key)
        out.append(line)
    return "".join(out).encode("utf-8") if changed else None


def _run_java(jar_path: Path, check_only: bool) -> dict[str, bytes] | int:
    with tempfile.TemporaryDirectory(prefix="s15_is_") as td:
        tdir = Path(td)
        java_file = tdir / "PatchS15Irons.java"
        java_file.write_text(JAVA_SOURCE, encoding="utf-8")
        asm_cp = ";".join(str(p) for p in find_asm_jars())
        rc = subprocess.run([find_java_tool("javac"), "-cp", asm_cp, "-d", str(tdir), str(java_file)],
                            capture_output=True, text=True)
        if rc.returncode != 0:
            raise RuntimeError(f"javac failed:\n{rc.stdout}\n{rc.stderr}")
        work = tdir / "classes"
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    raise RuntimeError(f"Missing target class {rel} in {jar_path}")
                dst = work / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))
        cmd = [find_java_tool("java"), "-cp", f"{tdir};{asm_cp}", "PatchS15Irons",
               "--check" if check_only else "--apply", str(work), *TARGET_CLASSES]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"PatchS15Irons failed rc={res.returncode}\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
        if check_only:
            for line in res.stdout.splitlines():
                if line.startswith("PENDING="):
                    return int(line.split("=", 1)[1])
            raise RuntimeError(f"No PENDING= in output: {res.stdout}")
        return {rel: (work / rel).read_bytes() for rel in TARGET_CLASSES}


def check_jar(jar_path: Path) -> bool:
    pending = _run_java(jar_path, True)
    extra = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for n in ARMOR_STAND_NBTS:
            if n in names and _patch_spawn_pos_nbt(zf.read(n)) is not None:
                extra += 1
        if AZURE_LANG in names and _patch_azure_lang(zf.read(AZURE_LANG)) is not None:
            extra += 1
    return (pending == 0) and (extra == 0)


def apply_jar(jar_path: Path) -> int:
    repl = _run_java(jar_path, False)
    assert isinstance(repl, dict)
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for n in ARMOR_STAND_NBTS:
            if n in names:
                upd = _patch_spawn_pos_nbt(zf.read(n))
                if upd is not None:
                    repl[n] = upd
        if AZURE_LANG in names:
            upd = _patch_azure_lang(zf.read(AZURE_LANG))
            if upd is not None:
                repl[AZURE_LANG] = upd
        changed = sum(1 for k, v in repl.items() if zf.read(k) != v)
    if changed == 0:
        return 0
    rewrite_jar_atomic(jar_path, repl)
    return changed


def self_test(src_jar: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="s15_is_test_") as td:
        tdir = Path(td)
        a = tdir / "a.jar"
        b = tdir / "b.jar"
        shutil.copy2(src_jar, a)
        shutil.copy2(src_jar, b)
        neg = not check_jar(a)
        n1 = apply_jar(a)
        h1 = sha256_file(a)
        n2 = apply_jar(a)
        h2 = sha256_file(a)
        apply_jar(b)
        hb = sha256_file(b)
        with zipfile.ZipFile(a, "r") as zf:
            names = zf.namelist()
            dups = len(names) - len(set(names))
            tz = zf.testzip()
            bad_jij = [n for n in names if n.startswith("META-INF/jarjar/") and n.endswith(".jar") and zf.getinfo(n).compress_type != zipfile.ZIP_STORED]
        ok = neg and check_jar(a) and n1 > 0 and n2 == 0 and h1 == h2 == hb and tz is None and not bad_jij and dups == 0
        print(f"SELF_TEST {'OK' if ok else 'FAIL'}: patched={n1} IDEM={n2==0 and h1==h2} DET={h1==hb} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} sha256={h1}")
        if not ok:
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        self_test(args.jar)
        return 0
    if args.check:
        ok = check_jar(args.jar)
        print("OK" if ok else "NEEDS_PATCH")
        return 0 if ok else 1
    if args.apply:
        n = apply_jar(args.jar)
        print(f"APPLIED={n} sha256={sha256_file(args.jar)}")
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
