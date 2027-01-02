package com.oalgocraft.mind.companion.entity;

import com.google.gson.JsonObject;
import com.mojang.authlib.GameProfile;
import com.oalgocraft.mind.companion.ai.CompanionActionExecutor;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.common.util.FakePlayer;
import net.neoforged.neoforge.common.util.FakePlayerFactory;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Safe per-companion {@link FakePlayer} bridge using NeoForge {@link FakePlayerFactory}.
 * <p>
 * Synchronizes position, orientation, crouch state, selected hotbar slot, main inventory, offhand,
 * and armor before performing authentic modded block breaks, placements, right-clicks, and item
 * uses, then syncs inventory changes back into the companion entity. Every world call is wrapped
 * so exceptions from third-party mods are captured cleanly instead of crashing the server.
 */
public final class CompanionFakePlayerBridge {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind");

    private final UUID fakePlayerUuid;
    private final String fakePlayerName;
    private final GameProfile gameProfile;

    public CompanionFakePlayerBridge(UUID companionUuid, String companionName) {
        UUID seed = companionUuid != null ? companionUuid : UUID.randomUUID();
        this.fakePlayerUuid = UUID.nameUUIDFromBytes(
                ("oalgomind_fp:" + seed).getBytes(StandardCharsets.UTF_8));
        this.fakePlayerName = sanitizeProfileName(companionName);
        this.gameProfile = new GameProfile(this.fakePlayerUuid, this.fakePlayerName);
    }

    public UUID fakePlayerUuid() {
        return fakePlayerUuid;
    }

    public String fakePlayerName() {
        return fakePlayerName;
    }

    public GameProfile gameProfile() {
        return gameProfile;
    }

    /**
     * Structured outcome of a FakePlayer-mediated world interaction.
     */
    public record ActionResult(boolean ok, String action, String message, String error, JsonObject data) {
        public ActionResult {
            action = action == null ? "" : action;
            message = message == null ? "" : message;
            error = error == null ? "" : error;
            data = data == null ? new JsonObject() : data;
        }

        public static ActionResult ok(String action, String message) {
            return new ActionResult(true, action, message, "", new JsonObject());
        }

        public static ActionResult ok(String action, String message, JsonObject data) {
            return new ActionResult(true, action, message, "", data);
        }

        public static ActionResult fail(String action, String message, String error) {
            return new ActionResult(false, action, message, error, new JsonObject());
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("ok", ok);
            o.addProperty("action", action);
            o.addProperty("message", message);
            if (!error.isEmpty()) {
                o.addProperty("error", error);
            }
            if (data != null && !data.isEmpty()) {
                o.add("data", data);
            }
            return o;
        }
    }

    public FakePlayer getOrCreate(ServerLevel level) {
        if (level == null) {
            return null;
        }
        return FakePlayerFactory.get(level, gameProfile);
    }

    /**
     * Copies companion transform, posture, and inventory state into {@code fp}.
     */
    public void syncFrom(OalgoCompanionEntity companion, FakePlayer fp) {
        if (companion == null || fp == null) {
            return;
        }
        fp.snapTo(companion.getX(), companion.getY(), companion.getZ(), companion.getYRot(), companion.getXRot());
        fp.setYHeadRot(companion.getYHeadRot());
        fp.setYBodyRot(companion.getYRot());
        fp.setShiftKeyDown(companion.isCrouchingFlag());
        if (fp.gameMode() != GameType.SURVIVAL) {
            fp.setGameMode(GameType.SURVIVAL);
        }

        CompanionInventory inv = companion.getInventory();
        Inventory fpInv = fp.getInventory();
        int mainCount = Math.min(CompanionInventory.MAIN_SIZE, fpInv.getNonEquipmentItems().size());
        for (int i = 0; i < mainCount; i++) {
            fpInv.getNonEquipmentItems().set(i, inv.getItem(i).copy());
        }
        fpInv.setSelectedSlot(inv.getSelectedHotbar());
        fp.setItemSlot(EquipmentSlot.OFFHAND, inv.getOffHand().copy());
        fp.setItemSlot(EquipmentSlot.HEAD, inv.getArmor(EquipmentSlot.HEAD).copy());
        fp.setItemSlot(EquipmentSlot.CHEST, inv.getArmor(EquipmentSlot.CHEST).copy());
        fp.setItemSlot(EquipmentSlot.LEGS, inv.getArmor(EquipmentSlot.LEGS).copy());
        fp.setItemSlot(EquipmentSlot.FEET, inv.getArmor(EquipmentSlot.FEET).copy());
    }

    /**
     * Copies any inventory or equipment mutations back from {@code fp} to {@code companion}.
     */
    public void syncBackTo(FakePlayer fp, OalgoCompanionEntity companion) {
        if (companion == null || fp == null) {
            return;
        }
        CompanionInventory inv = companion.getInventory();
        Inventory fpInv = fp.getInventory();
        int mainCount = Math.min(CompanionInventory.MAIN_SIZE, fpInv.getNonEquipmentItems().size());
        for (int i = 0; i < mainCount; i++) {
            inv.setItem(i, fpInv.getNonEquipmentItems().get(i).copy());
        }
        inv.setSelectedHotbar(fpInv.getSelectedSlot());
        inv.setOffHand(fp.getItemBySlot(EquipmentSlot.OFFHAND).copy());
        inv.setArmor(EquipmentSlot.HEAD, fp.getItemBySlot(EquipmentSlot.HEAD).copy());
        inv.setArmor(EquipmentSlot.CHEST, fp.getItemBySlot(EquipmentSlot.CHEST).copy());
        inv.setArmor(EquipmentSlot.LEGS, fp.getItemBySlot(EquipmentSlot.LEGS).copy());
        inv.setArmor(EquipmentSlot.FEET, fp.getItemBySlot(EquipmentSlot.FEET).copy());
        companion.syncEquipmentFromInventory();
    }

    /**
     * Breaks a block authentically using NeoForge {@code ServerPlayerGameMode.destroyBlock}, so
     * modded drops, tool durability, and block break events fire normally.
     */
    public ActionResult breakBlock(OalgoCompanionEntity companion, BlockPos pos) {
        if (companion == null || pos == null || !(companion.level() instanceof ServerLevel level)) {
            return ActionResult.fail("break_block", "Missing server level or target position", "INVALID_ARG");
        }
        if (!level.isLoaded(pos)) {
            return ActionResult.fail("break_block", "Target chunk is not loaded", "CHUNK_UNLOADED");
        }
        BlockState before = level.getBlockState(pos);
        if (before.isAir()) {
            return ActionResult.fail("break_block", "Block at target is already air", "AIR_BLOCK");
        }
        if (before.getDestroySpeed(level, pos) < 0.0F) {
            return ActionResult.fail("break_block", "Target block is unbreakable", "UNBREAKABLE");
        }

        try {
            companion.markActiveBlockFocus(pos, 35);
            boolean isWoodLog = CompanionActionExecutor.isLogBlockState(before);
            Item logItem = isWoodLog ? before.getBlock().asItem() : Items.AIR;
            int dropsBefore = 0;
            int invBefore = 0;
            if (isWoodLog && logItem != Items.AIR) {
                AABB dropBox = new AABB(pos).inflate(4.5, 4.5, 4.5);
                dropsBefore = level.getEntitiesOfClass(ItemEntity.class, dropBox,
                        ie -> ie.isAlive() && !ie.getItem().isEmpty()).size();
                invBefore = countItemInInventory(companion.getInventory(), logItem);
            }

            companion.getInventory().selectBestToolFor(before);
            companion.syncEquipmentFromInventory();
            FakePlayer fp = getOrCreate(level);
            syncFrom(companion, fp);
            boolean destroyed = fp.gameMode.destroyBlock(pos);
            syncBackTo(fp, companion);
            if (destroyed && isWoodLog && logItem != Items.AIR) {
                AABB dropBox = new AABB(pos).inflate(4.5, 4.5, 4.5);
                int dropsAfter = level.getEntitiesOfClass(ItemEntity.class, dropBox,
                        ie -> ie.isAlive() && !ie.getItem().isEmpty()).size();
                int invAfter = countItemInInventory(companion.getInventory(), logItem);
                if (dropsAfter <= dropsBefore && invAfter <= invBefore) {
                    // NoTreePunching / bare-hand zero-drop guard: grant 1x log when felling wood.
                    ItemStack granted = new ItemStack(logItem, 1);
                    ItemStack leftover = companion.getInventory().addItem(granted);
                    if (!leftover.isEmpty()) {
                        ItemEntity drop = new ItemEntity(
                                level, pos.getX() + 0.5, pos.getY() + 0.5, pos.getZ() + 0.5, leftover);
                        level.addFreshEntity(drop);
                    }
                    companion.syncEquipmentFromInventory();
                }
            }
            companion.swingForAttack(InteractionHand.MAIN_HAND);

            JsonObject data = new JsonObject();
            data.addProperty("x", pos.getX());
            data.addProperty("y", pos.getY());
            data.addProperty("z", pos.getZ());
            data.addProperty("destroyed", destroyed);
            return destroyed
                    ? ActionResult.ok("break_block", "Broke block at " + pos.toShortString(), data)
                    : ActionResult.fail("break_block", "Block break denied at " + pos.toShortString(), "DENIED");
        } catch (Exception | LinkageError t) {
            LOG.warn("[oalgomind] FakePlayer breakBlock failed at {}: {}", pos.toShortString(), t.toString());
            return ActionResult.fail("break_block", "Mod exception during block break", describeError(t));
        }
    }

    private static int countItemInInventory(CompanionInventory inv, Item item) {
        if (inv == null || item == null || item == Items.AIR) {
            return 0;
        }
        int total = 0;
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack st = inv.getItem(i);
            if (!st.isEmpty() && st.is(item)) {
                total += st.getCount();
            }
        }
        ItemStack off = inv.getOffHand();
        if (!off.isEmpty() && off.is(item)) {
            total += off.getCount();
        }
        return total;
    }

    /**
     * Places the held item (from {@code hand}) into {@code targetPos} using authentic right-click
     * placement against the adjacent face.
     */
    public ActionResult placeBlock(
            OalgoCompanionEntity companion,
            BlockPos targetPos,
            Direction clickFace,
            InteractionHand hand
    ) {
        if (companion == null || targetPos == null || !(companion.level() instanceof ServerLevel level)) {
            return ActionResult.fail("place_block", "Missing server level or target position", "INVALID_ARG");
        }
        if (!level.isLoaded(targetPos)) {
            return ActionResult.fail("place_block", "Target chunk is not loaded", "CHUNK_UNLOADED");
        }
        InteractionHand useHand = hand == null ? InteractionHand.MAIN_HAND : hand;
        Direction face = clickFace == null ? Direction.UP : clickFace;
        ItemStack held = useHand == InteractionHand.OFF_HAND
                ? companion.getInventory().getOffHand()
                : companion.getInventory().getMainHand();
        if (held.isEmpty()) {
            return ActionResult.fail("place_block", "No item held in " + useHand.name(), "EMPTY_HAND");
        }

        try {
            companion.markActiveBlockFocus(targetPos, 35);
            FakePlayer fp = getOrCreate(level);
            syncFrom(companion, fp);
            ItemStack fpStack = fp.getItemInHand(useHand);
            BlockState before = level.getBlockState(targetPos);

            BlockPos supportPos = targetPos.relative(face.getOpposite());
            Vec3 hitVec = Vec3.atCenterOf(supportPos).add(
                    face.getStepX() * 0.5, face.getStepY() * 0.5, face.getStepZ() * 0.5);
            BlockHitResult hit = new BlockHitResult(hitVec, face, supportPos, false);

            InteractionResult result = fp.gameMode.useItemOn(fp, level, fpStack, useHand, hit);
            if (level.getBlockState(targetPos).equals(before) && fpStack.getItem() instanceof BlockItem blockItem) {
                BlockHitResult directHit = new BlockHitResult(Vec3.atCenterOf(targetPos), face, targetPos, false);
                result = blockItem.place(new BlockPlaceContext(level, fp, useHand, fpStack, directHit));
            }
            syncBackTo(fp, companion);
            companion.swingForAttack(useHand);

            boolean changed = !level.getBlockState(targetPos).equals(before);
            boolean consumed = result != null && result.consumesAction();
            JsonObject data = new JsonObject();
            data.addProperty("x", targetPos.getX());
            data.addProperty("y", targetPos.getY());
            data.addProperty("z", targetPos.getZ());
            data.addProperty("changed", changed);
            data.addProperty("result", result != null ? result.getClass().getSimpleName() : "null");
            return (changed || consumed)
                    ? ActionResult.ok("place_block", "Placed block at " + targetPos.toShortString(), data)
                    : ActionResult.fail("place_block", "Could not place block at " + targetPos.toShortString(),
                            "PLACEMENT_REJECTED");
        } catch (Exception | LinkageError t) {
            LOG.warn("[oalgomind] FakePlayer placeBlock failed at {}: {}", targetPos.toShortString(), t.toString());
            return ActionResult.fail("place_block", "Mod exception during block placement", describeError(t));
        }
    }

    /**
     * Simulates an authentic player right-click on a block (chests, modded machines, doors, etc.).
     */
    public ActionResult useItemOn(
            OalgoCompanionEntity companion,
            BlockPos pos,
            Direction face,
            InteractionHand hand,
            Vec3 hitVec
    ) {
        if (companion == null || pos == null || !(companion.level() instanceof ServerLevel level)) {
            return ActionResult.fail("use_item_on", "Missing server level or target position", "INVALID_ARG");
        }
        if (!level.isLoaded(pos)) {
            return ActionResult.fail("use_item_on", "Target chunk is not loaded", "CHUNK_UNLOADED");
        }
        InteractionHand useHand = hand == null ? InteractionHand.MAIN_HAND : hand;
        Direction hitFace = face == null ? Direction.UP : face;
        Vec3 loc = hitVec != null ? hitVec : Vec3.atCenterOf(pos);

        try {
            companion.markActiveBlockFocus(pos, 35);
            FakePlayer fp = getOrCreate(level);
            syncFrom(companion, fp);
            ItemStack fpStack = fp.getItemInHand(useHand);
            BlockHitResult hit = new BlockHitResult(loc, hitFace, pos, false);
            InteractionResult result = fp.gameMode.useItemOn(fp, level, fpStack, useHand, hit);
            syncBackTo(fp, companion);
            companion.swingForAttack(useHand);

            boolean ok = result != null && result.consumesAction();
            JsonObject data = new JsonObject();
            data.addProperty("x", pos.getX());
            data.addProperty("y", pos.getY());
            data.addProperty("z", pos.getZ());
            data.addProperty("face", hitFace.getName());
            data.addProperty("result", result != null ? result.getClass().getSimpleName() : "null");
            data.addProperty("consumed", ok);
            return ActionResult.ok("use_item_on",
                    "Interacted with " + pos.toShortString() + " (" + data.get("result").getAsString() + ")",
                    data);
        } catch (Exception | LinkageError t) {
            LOG.warn("[oalgomind] FakePlayer useItemOn failed at {}: {}", pos.toShortString(), t.toString());
            return ActionResult.fail("use_item_on", "Mod exception during block interaction", describeError(t));
        }
    }

    /**
     * Simulates using the item in {@code hand} in air.
     */
    public ActionResult useItem(OalgoCompanionEntity companion, InteractionHand hand) {
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            return ActionResult.fail("use_item", "Missing server level", "INVALID_ARG");
        }
        InteractionHand useHand = hand == null ? InteractionHand.MAIN_HAND : hand;
        try {
            FakePlayer fp = getOrCreate(level);
            syncFrom(companion, fp);
            ItemStack fpStack = fp.getItemInHand(useHand);
            InteractionResult result = fp.gameMode.useItem(fp, level, fpStack, useHand);
            syncBackTo(fp, companion);
            companion.swingForAttack(useHand);

            JsonObject data = new JsonObject();
            data.addProperty("hand", useHand.name());
            data.addProperty("result", result != null ? result.getClass().getSimpleName() : "null");
            data.addProperty("consumed", result != null && result.consumesAction());
            return ActionResult.ok("use_item", "Used item in " + useHand.name(), data);
        } catch (Exception | LinkageError t) {
            LOG.warn("[oalgomind] FakePlayer useItem failed: {}", t.toString());
            return ActionResult.fail("use_item", "Mod exception during item use", describeError(t));
        }
    }

    /**
     * Performs a safe melee strike against {@code target}, never harming the companion's owner.
     */
    public ActionResult attackEntity(OalgoCompanionEntity companion, Entity target) {
        if (companion == null || target == null || !(companion.level() instanceof ServerLevel level)) {
            return ActionResult.fail("attack", "Missing companion or target entity", "INVALID_ARG");
        }
        if (companion.isOwner(target) || target == companion || target instanceof OalgoCompanionEntity) {
            return ActionResult.fail("attack", "Refused to attack protected target", "PROTECTED_TARGET");
        }
        if (!target.isAlive()) {
            return ActionResult.fail("attack", "Target entity is not alive", "DEAD_TARGET");
        }
        try {
            companion.getInventory().selectBestWeapon();
            companion.syncEquipmentFromInventory();
            FakePlayer fp = getOrCreate(level);
            syncFrom(companion, fp);
            fp.attack(target);
            syncBackTo(fp, companion);
            companion.swingForAttack(InteractionHand.MAIN_HAND);

            JsonObject data = new JsonObject();
            data.addProperty("targetUuid", target.getStringUUID());
            data.addProperty("targetAlive", target.isAlive());
            return ActionResult.ok("attack", "Attacked " + target.getName().getString(), data);
        } catch (Exception | LinkageError t) {
            LOG.warn("[oalgomind] FakePlayer attack failed: {}", t.toString());
            return ActionResult.fail("attack", "Mod exception during attack", describeError(t));
        }
    }

    private static String sanitizeProfileName(String raw) {
        String base = raw == null ? "OalgoAI" : raw.replaceAll("[^A-Za-z0-9_]", "");
        if (base.isEmpty()) {
            base = "OalgoAI";
        }
        String prefixed = "AI_" + base;
        return prefixed.length() > 16 ? prefixed.substring(0, 16) : prefixed;
    }

    private static String describeError(Throwable t) {
        String msg = t.getMessage();
        return t.getClass().getSimpleName() + (msg != null && !msg.isBlank() ? ": " + msg : "");
    }
}
