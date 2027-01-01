package com.oalgocraft.mind.companion.entity;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.voice.CompanionVoiceManager;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.function.Consumer;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.PathfinderMob;
import net.minecraft.world.entity.Pose;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.food.FoodProperties;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Embodied server-side AI companion entity (clean-room, zero client/voicechat dependencies).
 * <p>
 * Never despawns, persists full profile &amp; inventory via MC 26.4 {@link ValueInput}/{@link ValueOutput},
 * syncs display/voice/FBX/GoGoLoco/auto-emote/favorite-outfit state via {@link SynchedEntityData},
 * performs gentle survival upkeep (food, natural regen, auto-eat, item pickup), supports GoGoLoco
 * auto-stand on movement, and exposes clean hooks for AI task/goal wiring.
 */
public class OalgoCompanionEntity extends PathfinderMob {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind");

    public static final float WIDTH = 0.6F;
    public static final float HEIGHT = 1.8F;
    public static final float EYE_HEIGHT = 1.62F;
    public static final int MAX_FOOD_LEVEL = 20;
    public static final int MIN_IDLE_FOOD_LEVEL = 4;
    public static final double ITEM_PICKUP_RANGE = 2.6;
    public static final double SAY_BROADCAST_RADIUS = 32.0;
    public static final int LOW_AIR_SWIM_THRESHOLD = 160;
    public static final int EMERGENCY_AIR_RESCUE_THRESHOLD = 60;
    /** Horizontal squared speed threshold (~0.05 blocks/tick) triggering GoGoLoco auto-stand. */
    public static final double AUTO_STAND_MOVE_SPEED_SQ = 0.0025;
    /** Grace period after setting a pose so residual stopping momentum does not immediately cancel it. */
    public static final int AUTO_STAND_GRACE_TICKS = 10;

    private static final EntityDataAccessor<String> DATA_COMPANION_NAME =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<String> DATA_ROLE =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<String> DATA_SKIN_ID =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<Boolean> DATA_SLIM =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<String> DATA_STATUS_TEXT =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<String> DATA_ACTIVE_TASK =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<String> DATA_AI_MODE =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<String> DATA_OWNER_UUID =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<Integer> DATA_FOOD_LEVEL =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Boolean> DATA_CROUCHING =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_SPEAKING =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_VOICE_HEARING =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_VOICE_AMPLITUDE =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<String> DATA_FBX_MODEL =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<String> DATA_FBX_POSE =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<String> DATA_FBX_MENU_JSON =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<String> DATA_FBX_GOGOLOCO_JSON =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<Boolean> DATA_AUTO_EMOTES =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_AUTO_IDLE_POSE =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Integer> DATA_IDLE_DELAY_SEC =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<String> DATA_FAVORITE_OUTFITS_JSON =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<String> DATA_VOICE_PROFILE_JSON =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);

    private static final String KEY_PROFILE_ID = "ProfileId";
    private static final String KEY_NAME = "CompanionName";
    private static final String KEY_ROLE = "Role";
    private static final String KEY_SKIN_ID = "SkinId";
    private static final String KEY_SLIM = "Slim";
    private static final String KEY_PERSONALITY = "Personality";
    private static final String KEY_AI_MODE = "AiMode";
    private static final String KEY_AUTO_CHAT = "AutoChat";
    private static final String KEY_VOICE_ENABLED = "VoiceEnabled";
    private static final String KEY_OWNER_UUID = "OwnerUuid";
    private static final String KEY_OWNER_NAME = "OwnerName";
    private static final String KEY_STATUS_TEXT = "StatusText";
    private static final String KEY_ACTIVE_TASK = "ActiveTask";
    private static final String KEY_LAST_MESSAGE = "LastMessage";
    private static final String KEY_FOOD_LEVEL = "FoodLevel";
    private static final String KEY_SATURATION = "Saturation";
    private static final String KEY_EXHAUSTION = "Exhaustion";
    private static final String KEY_CROUCHING = "Crouching";
    private static final String KEY_MUTED = "Muted";
    private static final String KEY_FBX_MODEL = "FbxModel";
    private static final String KEY_FBX_POSE = "FbxPose";
    private static final String KEY_FBX_MENU_JSON = "FbxMenuJson";
    private static final String KEY_FBX_GOGOLOCO_JSON = "FbxGoGoLocoJson";
    private static final String KEY_AUTO_EMOTES = "AutoEmotes";
    private static final String KEY_AUTO_IDLE_POSE = "AutoIdlePose";
    private static final String KEY_IDLE_DELAY_SEC = "IdleDelaySec";
    private static final String KEY_FAVORITE_OUTFITS_JSON = "FavoriteOutfitsJson";
    private static final String KEY_VOICE_PROFILE_JSON = "VoiceProfileJson";
    private static final String KEY_INVENTORY = "CompanionInventory";

    private final CompanionInventory inventory = new CompanionInventory();
    private volatile CompanionFakePlayerBridge fakePlayerBridge;
    private volatile CompanionProfile profile = CompanionProfile.defaultPreset();

    private float saturation = 5.0F;
    private float exhaustion = 0.0F;
    private int regenCooldownTicks = 0;
    private int autoEatCooldownTicks = 0;
    private int voiceHearingTimerTicks = 0;
    private int pickupScanTicks = 0;
    private int pickupSuppressTicks = 0;
    private int hazardRescueCooldownTicks = 0;
    private int equipSyncTicks = 0;
    private int autoStandGraceTicks = 0;
    private volatile String lastMessage = "";
    private volatile long lastGiftTimeMs = 0L;
    private volatile boolean muted = false;
    private volatile boolean initHooksCalled = false;
    private volatile Consumer<OalgoCompanionEntity> tickHook;

    @SuppressWarnings("this-escape") // Mob.setPersistenceRequired/setCanPickUpLoot only mutate Mob fields.
    public OalgoCompanionEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.setPersistenceRequired();
        this.setCanPickUpLoot(false);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, 20.0)
                .add(Attributes.MOVEMENT_SPEED, 0.30)
                .add(Attributes.ATTACK_DAMAGE, 2.0)
                .add(Attributes.FOLLOW_RANGE, 48.0)
                .add(Attributes.ARMOR, 0.0)
                .add(Attributes.STEP_HEIGHT, 1.05)
                .add(Attributes.BLOCK_INTERACTION_RANGE, 5.5)
                .add(Attributes.ENTITY_INTERACTION_RANGE, 3.5);
    }

    /**
     * Pure-Java anti-drown &amp; hazard rescue predicate: returns {@code true} when the companion
     * must immediately escape to safe dry land (touching lava, falling into void, or critically
     * low oxygen while submerged in water/modded fluid).
     */
    public static boolean shouldTriggerHazardRescue(
            boolean inLava,
            boolean submergedOrInFluid,
            int airSupply,
            double y,
            int worldMinY
    ) {
        if (inLava) {
            return true;
        }
        if (Double.isFinite(y) && y < worldMinY + 2.0) {
            return true;
        }
        return submergedOrInFluid && airSupply <= EMERGENCY_AIR_RESCUE_THRESHOLD;
    }

    /**
     * Pure-Java predicate determining whether an active GoGoLoco pose should automatically stand up
     * when the companion begins walking or pathfinding.
     */
    public static boolean shouldAutoStandOnMove(
            String fbxPose,
            boolean autoStand,
            boolean poseLock,
            double horizontalSpeedSq,
            boolean hasActiveNavigationPath
    ) {
        return CompanionProfile.shouldAutoStandOnMove(
                fbxPose, autoStand, poseLock, horizontalSpeedSq, hasActiveNavigationPath
        );
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_COMPANION_NAME, "Antigravity");
        builder.define(DATA_ROLE, CompanionProfile.ROLE_ASSISTANT);
        builder.define(DATA_SKIN_ID, CompanionProfile.SKIN_ANTIGRAVITY);
        builder.define(DATA_SLIM, false);
        builder.define(DATA_STATUS_TEXT, "Idle");
        builder.define(DATA_ACTIVE_TASK, "");
        builder.define(DATA_AI_MODE, CompanionProfile.AI_MODE_HYBRID);
        builder.define(DATA_OWNER_UUID, "");
        builder.define(DATA_FOOD_LEVEL, MAX_FOOD_LEVEL);
        builder.define(DATA_CROUCHING, false);
        builder.define(DATA_SPEAKING, false);
        builder.define(DATA_VOICE_HEARING, false);
        builder.define(DATA_VOICE_AMPLITUDE, -1.0F);
        builder.define(DATA_FBX_MODEL, "");
        builder.define(DATA_FBX_POSE, "");
        builder.define(DATA_FBX_MENU_JSON, CompanionProfile.EMPTY_FBX_MENU_JSON);
        builder.define(DATA_FBX_GOGOLOCO_JSON, CompanionProfile.DEFAULT_FBX_GOGOLOCO_JSON);
        builder.define(DATA_AUTO_EMOTES, CompanionProfile.DEFAULT_AUTO_EMOTES);
        builder.define(DATA_AUTO_IDLE_POSE, CompanionProfile.DEFAULT_AUTO_IDLE_POSE);
        builder.define(DATA_IDLE_DELAY_SEC, CompanionProfile.DEFAULT_IDLE_DELAY_SEC);
        builder.define(DATA_FAVORITE_OUTFITS_JSON, CompanionProfile.EMPTY_FAVORITE_OUTFITS_JSON);
        builder.define(DATA_VOICE_PROFILE_JSON, CompanionProfile.DEFAULT_VOICE_PROFILE_JSON);
    }

    @Override
    public boolean isPersistenceRequired() {
        return true;
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return false;
    }

    @Override
    public void onAddedToLevel() {
        super.onAddedToLevel();
        if (!level().isClientSide() && level() instanceof ServerLevel serverLevel) {
            CompanionManager.registerLoaded(serverLevel, this);
            if (!initHooksCalled) {
                initHooksCalled = true;
                CompanionManager.invokeEntityInitHooks(this);
            }
            syncEquipmentFromInventory();
        }
    }

    @Override
    public void remove(RemovalReason reason) {
        if (!level().isClientSide()) {
            CompanionManager.unregister(this);
        }
        super.remove(reason);
    }

    @Override
    public void setTarget(LivingEntity target) {
        if (target != null && (isOwner(target) || target == this || target instanceof OalgoCompanionEntity)) {
            return;
        }
        super.setTarget(target);
    }

    @Override
    public boolean canAttack(LivingEntity target) {
        if (target == null || isOwner(target) || target == this || target instanceof OalgoCompanionEntity) {
            return false;
        }
        return super.canAttack(target);
    }

    @Override
    public boolean doHurtTarget(ServerLevel level, Entity target) {
        if (target == null || isOwner(target) || target == this || target instanceof OalgoCompanionEntity) {
            return false;
        }
        return super.doHurtTarget(level, target);
    }

    @Override
    public boolean hurtServer(ServerLevel level, DamageSource source, float amount) {
        Entity attacker = source != null ? source.getEntity() : null;
        if (attacker instanceof OalgoCompanionEntity other && other.getOwnerUuidStr().equals(getOwnerUuidStr())
                && !getOwnerUuidStr().isEmpty()) {
            return false;
        }
        return super.hurtServer(level, source, amount);
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (level().isClientSide() || !isAlive()) {
            return;
        }

        // Keep vanilla posture synchronized with companion crouching flag.
        boolean crouch = isCrouchingFlag();
        if (isShiftKeyDown() != crouch) {
            setShiftKeyDown(crouch);
            setPose(crouch ? Pose.CROUCHING : Pose.STANDING);
        }

        // GoGoLoco auto-stand: smoothly exit sit/lay/pose when walking or pathfinding unless poseLock is ON.
        if (autoStandGraceTicks > 0) {
            autoStandGraceTicks--;
        } else {
            String activePose = getFbxPose();
            if (!activePose.isEmpty()) {
                CompanionProfile.GoGoLocoState gogo = getFbxGoGoLocoState();
                boolean navigating = getNavigation() != null && !getNavigation().isDone();
                double horizSpeedSq = getDeltaMovement().horizontalDistanceSqr();
                if (shouldAutoStandOnMove(activePose, gogo.autoStand(), gogo.poseLock(), horizSpeedSq, navigating)) {
                    setFbxPose("");
                }
            }
        }

        if (voiceHearingTimerTicks > 0) {
            voiceHearingTimerTicks--;
            if (voiceHearingTimerTicks == 0 && isVoiceHearing()) {
                setVoiceHearing(false);
            }
        }

        if (isSpeaking()) {
            float liveAmplitude = CompanionVoiceManager.getInstance().getCurrentPlaybackAmplitude(getUUID());
            setVoiceAmplitude(liveAmplitude);
        } else if (getVoiceAmplitude() >= 0.0F) {
            setVoiceAmplitude(-1.0F);
        }

        if (level() instanceof ServerLevel serverLevel) {
            tickSurvival(serverLevel);
            if (pickupSuppressTicks > 0) {
                pickupSuppressTicks--;
            } else {
                int pickupInterval = getActiveTask().isEmpty() ? 10 : 5;
                if (++pickupScanTicks >= pickupInterval) {
                    pickupScanTicks = 0;
                    pickupNearbyItems(serverLevel);
                }
            }
        }

        if (++equipSyncTicks >= 20) {
            equipSyncTicks = 0;
            syncEquipmentFromInventory();
        }

        Consumer<OalgoCompanionEntity> localHook = this.tickHook;
        if (localHook != null) {
            try {
                localHook.accept(this);
            } catch (Exception | LinkageError t) {
                LOG.warn("[oalgomind] Companion local tickHook failed for {}: {}", getCompanionName(), t.toString());
            }
        }
        CompanionManager.invokeEntityTickHooks(this);
    }

    public void suppressItemPickup(int ticks) {
        this.pickupSuppressTicks = Math.max(this.pickupSuppressTicks, Math.max(0, ticks));
    }

    public boolean isItemPickupSuppressed() {
        return this.pickupSuppressTicks > 0;
    }

    private void tickSurvival(ServerLevel level) {
        double moveSq = getDeltaMovement().horizontalDistanceSqr();
        if (moveSq > 0.0025) {
            exhaustion += 0.006F;
        } else if (!getActiveTask().isEmpty()) {
            exhaustion += 0.003F;
        }

        int food = getFoodLevel();
        if (exhaustion >= 4.0F) {
            exhaustion -= 4.0F;
            if (saturation > 0.0F) {
                saturation = Math.max(0.0F, saturation - 1.0F);
            } else if (food > MIN_IDLE_FOOD_LEVEL || (food > 0 && getTarget() != null)) {
                food = Math.max(0, food - 1);
                setFoodLevel(food);
            }
        }

        if (regenCooldownTicks > 0) {
            regenCooldownTicks--;
        }
        if (autoEatCooldownTicks > 0) {
            autoEatCooldownTicks--;
        }

        if (food >= 18 && getHealth() < getMaxHealth() && regenCooldownTicks <= 0) {
            heal(1.0F);
            exhaustion += 1.5F;
            regenCooldownTicks = 60;
        }

        boolean needsFood = food <= 14 || (getHealth() < getMaxHealth() * 0.7F && food < MAX_FOOD_LEVEL);
        if (needsFood && autoEatCooldownTicks <= 0) {
            if (tryAutoEat()) {
                autoEatCooldownTicks = 40;
            } else {
                autoEatCooldownTicks = 100;
            }
        }
        if (hazardRescueCooldownTicks > 0) {
            hazardRescueCooldownTicks--;
        }
        boolean inFluid = isInWater() || isUnderWater() || isInLava()
                || (level.isLoaded(blockPosition()) && (!level.getFluidState(blockPosition()).isEmpty()
                || !level.getFluidState(blockPosition().above()).isEmpty()));
        if (inFluid) {
            // Active upward swim assist even in modded fluids (e.g. liquid latex) that vanilla FloatGoal ignores.
            getJumpControl().jump();
            Vec3 v = getDeltaMovement();
            double minUp = (isUnderWater() || isInLava() || getAirSupply() < LOW_AIR_SWIM_THRESHOLD) ? 0.16 : 0.09;
            if (v.y < minUp) {
                setDeltaMovement(v.x, minUp, v.z);
            }
        }
        if (shouldTriggerHazardRescue(isInLava(), inFluid && (isUnderWater() || getAirSupply() < getMaxAirSupply()),
                getAirSupply(), getY(), level.getMinY()) && hazardRescueCooldownTicks <= 0) {
            hazardRescueCooldownTicks = 40;
            net.minecraft.core.BlockPos safeSpot =
                    com.oalgocraft.mind.companion.ai.CompanionPathNavigator.findNearestDryBank(level, blockPosition(), 16);
            if (safeSpot != null) {
                teleportTo(safeSpot.getX() + 0.5, safeSpot.getY(), safeSpot.getZ() + 0.5);
                resetFallDistance();
                setDeltaMovement(Vec3.ZERO);
                setAirSupply(Math.max(getAirSupply(), LOW_AIR_SWIM_THRESHOLD));
                setStatusText("Escaped hazard");
            } else {
                findOnlineOwner().ifPresent(owner -> {
                    if (owner.level() instanceof ServerLevel ownerLevel) {
                        com.oalgocraft.mind.companion.ai.CompanionPathNavigator.teleportNear(
                                this, ownerLevel, owner.blockPosition());
                        setStatusText("Escaped hazard");
                    }
                });
            }
        } else if (inFluid && getAirSupply() < LOW_AIR_SWIM_THRESHOLD && getStatusText().equals("Idle")) {
            setStatusText("Swimming to safety");
        } else if (level.getGameTime() % 40L == 0L
                && (getStatusText().equals("Low oxygen") || getStatusText().equals("Swimming to safety")
                || getStatusText().equals("Escaped hazard"))
                && !inFluid) {
            setStatusText("Idle");
        }
    }

    private void pickupNearbyItems(ServerLevel level) {
        AABB box = getBoundingBox().inflate(ITEM_PICKUP_RANGE, 1.0, ITEM_PICKUP_RANGE);
        List<ItemEntity> items = level.getEntitiesOfClass(ItemEntity.class, box,
                item -> item.isAlive() && !item.hasPickUpDelay() && !item.getItem().isEmpty());
        if (items.isEmpty()) {
            return;
        }
        boolean changed = false;
        for (ItemEntity itemEntity : items) {
            ItemStack before = itemEntity.getItem();
            int prevCount = before.getCount();
            ItemStack leftover = inventory.addItem(before);
            if (leftover.getCount() < prevCount) {
                changed = true;
                if (leftover.isEmpty()) {
                    itemEntity.discard();
                } else {
                    itemEntity.setItem(leftover);
                }
                level.playSound(null, getX(), getY(), getZ(),
                        SoundEvents.ITEM_PICKUP, SoundSource.NEUTRAL, 0.25F,
                        ((getRandom().nextFloat() - getRandom().nextFloat()) * 0.7F + 1.0F) * 2.0F);
            }
        }
        if (changed) {
            inventory.autoEquipBestArmor();
            syncEquipmentFromInventory();
        }
    }

    @Override
    protected InteractionResult mobInteract(Player player, InteractionHand hand) {
        if (hand != InteractionHand.MAIN_HAND) {
            return super.mobInteract(player, hand);
        }
        if (level().isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        if (!(player instanceof ServerPlayer serverPlayer)) {
            return InteractionResult.PASS;
        }
        if (!CompanionManager.isAuthorizedForAi(serverPlayer)) {
            return InteractionResult.PASS;
        }

        getLookControl().setLookAt(serverPlayer, 30.0F, 30.0F);

        // Sneak + right-click: report status and action hint.
        if (serverPlayer.isShiftKeyDown()) {
            String task = getActiveTask().isEmpty() ? getStatusText() : getActiveTask();
            String msg = String.format(
                    "[AI %s] %s | HP %.1f/%.1f | Food %d/%d | Inv %d/%d | Mode %s | Voice %s",
                    getCompanionName(),
                    task,
                    getHealth(),
                    getMaxHealth(),
                    getFoodLevel(),
                    MAX_FOOD_LEVEL,
                    inventory.usedSlotCount(),
                    CompanionInventory.MAIN_SIZE,
                    getAiMode(),
                    (profile.voiceEnabled() && !muted) ? "on" : "muted"
            );
            serverPlayer.sendSystemMessage(Component.literal(msg));
            emitInteractEvent(serverPlayer, "status_prompt", "");
            return InteractionResult.SUCCESS_SERVER;
        }

        // Normal right-click with held item (owner or OP): accept gift.
        ItemStack held = serverPlayer.getItemInHand(hand);
        if (!held.isEmpty() && CompanionManager.canControl(serverPlayer, this)) {
            String itemId = itemIdOf(held);
            String itemName = held.getHoverName().getString();
            int countBefore = held.getCount();
            ItemStack leftover = inventory.addItem(held);
            int accepted = countBefore - leftover.getCount();
            if (accepted > 0) {
                serverPlayer.setItemInHand(hand, leftover);
                inventory.autoEquipBestArmor();
                syncEquipmentFromInventory();
                level().playSound(null, getX(), getY(), getZ(),
                        SoundEvents.ITEM_PICKUP, SoundSource.PLAYERS, 0.35F, 1.3F);
                String thanks = "Grazie per " + accepted + "x " + itemName + "!";
                lastMessage = thanks;
                this.lastGiftTimeMs = System.currentTimeMillis();
                serverPlayer.sendSystemMessage(Component.literal("[" + getCompanionName() + "] " + thanks));
                emitInteractEvent(serverPlayer, "gift", itemId + "x" + accepted);
                return InteractionResult.SUCCESS_SERVER;
            }
            serverPlayer.sendSystemMessage(Component.literal(
                    "[" + getCompanionName() + "] Inventario pieno! (" + CompanionInventory.MAIN_SIZE + "/36)"));
            return InteractionResult.SUCCESS_SERVER;
        }

        // Empty-hand right-click: greet.
        String greeting = "Ciao " + serverPlayer.getName().getString() + "! Dimmi pure cosa serve (@"
                + getCompanionName() + " o /mind).";
        lastMessage = greeting;
        serverPlayer.sendSystemMessage(Component.literal("[" + getCompanionName() + "] " + greeting));
        emitInteractEvent(serverPlayer, "greet", "");
        return InteractionResult.SUCCESS_SERVER;
    }

    private void emitInteractEvent(ServerPlayer player, String action, String detail) {
        JsonObject payload = new JsonObject();
        payload.addProperty("companionUuid", getStringUUID());
        payload.addProperty("companionName", getCompanionName());
        payload.addProperty("playerUuid", player.getStringUUID());
        payload.addProperty("playerName", player.getName().getString());
        payload.addProperty("action", action);
        if (detail != null && !detail.isEmpty()) {
            payload.addProperty("detail", detail);
        }
        CompanionManager.publishEvent("companion.interact", payload);
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput out) {
        super.addAdditionalSaveData(out);
        CompanionProfile p = this.profile;
        out.putString(KEY_PROFILE_ID, p.id());
        out.putString(KEY_NAME, getCompanionName());
        out.putString(KEY_ROLE, getRole());
        out.putString(KEY_SKIN_ID, getSkinId());
        out.putBoolean(KEY_SLIM, isSlim());
        out.putString(KEY_PERSONALITY, p.personality());
        out.putString(KEY_AI_MODE, getAiMode());
        out.putBoolean(KEY_AUTO_CHAT, p.autoChat());
        out.putBoolean(KEY_VOICE_ENABLED, p.voiceEnabled());
        out.putString(KEY_OWNER_UUID, getOwnerUuidStr());
        out.putString(KEY_OWNER_NAME, p.ownerName());
        out.putString(KEY_STATUS_TEXT, getStatusText());
        out.putString(KEY_ACTIVE_TASK, getActiveTask());
        out.putString(KEY_LAST_MESSAGE, lastMessage);
        out.putInt(KEY_FOOD_LEVEL, getFoodLevel());
        out.putFloat(KEY_SATURATION, saturation);
        out.putFloat(KEY_EXHAUSTION, exhaustion);
        out.putBoolean(KEY_CROUCHING, isCrouchingFlag());
        out.putBoolean(KEY_MUTED, muted);
        out.putString(KEY_FBX_MODEL, getFbxModel());
        out.putString(KEY_FBX_POSE, getFbxPose());
        out.putString(KEY_FBX_MENU_JSON, getFbxMenuJson());
        out.putString(KEY_FBX_GOGOLOCO_JSON, getFbxGoGoLocoJson());
        out.putBoolean(KEY_AUTO_EMOTES, isAutoEmotes());
        out.putBoolean(KEY_AUTO_IDLE_POSE, isAutoIdlePose());
        out.putInt(KEY_IDLE_DELAY_SEC, getIdleDelaySec());
        out.putString(KEY_FAVORITE_OUTFITS_JSON, getFavoriteOutfitsJson());
        out.putString(KEY_VOICE_PROFILE_JSON, getVoiceProfileJson());
        inventory.save(out.child(KEY_INVENTORY));
    }

    @Override
    protected void readAdditionalSaveData(ValueInput in) {
        super.readAdditionalSaveData(in);
        String profileId = in.getStringOr(KEY_PROFILE_ID, CompanionProfile.defaultPreset().id());
        String name = in.getStringOr(KEY_NAME, "Antigravity");
        String role = in.getStringOr(KEY_ROLE, CompanionProfile.ROLE_ASSISTANT);
        String skinId = in.getStringOr(KEY_SKIN_ID, CompanionProfile.SKIN_ANTIGRAVITY);
        boolean slim = in.getBooleanOr(KEY_SLIM, false);
        String personality = in.getStringOr(KEY_PERSONALITY, CompanionProfile.defaultPreset().personality());
        String aiMode = in.getStringOr(KEY_AI_MODE, CompanionProfile.AI_MODE_HYBRID);
        boolean autoChat = in.getBooleanOr(KEY_AUTO_CHAT, true);
        boolean voiceEnabled = in.getBooleanOr(KEY_VOICE_ENABLED, true);
        String ownerUuid = in.getStringOr(KEY_OWNER_UUID, "");
        String ownerName = in.getStringOr(KEY_OWNER_NAME, "");
        String fbxModel = in.getStringOr(KEY_FBX_MODEL, "");
        String fbxPose = in.getStringOr(KEY_FBX_POSE, "");
        String fbxMenuJson = in.getStringOr(KEY_FBX_MENU_JSON, CompanionProfile.EMPTY_FBX_MENU_JSON);
        String fbxGoGoLocoJson = in.getStringOr(KEY_FBX_GOGOLOCO_JSON, CompanionProfile.DEFAULT_FBX_GOGOLOCO_JSON);
        boolean autoEmotes = in.getBooleanOr(KEY_AUTO_EMOTES, CompanionProfile.DEFAULT_AUTO_EMOTES);
        boolean autoIdlePose = in.getBooleanOr(KEY_AUTO_IDLE_POSE, CompanionProfile.DEFAULT_AUTO_IDLE_POSE);
        int idleDelaySec = in.getIntOr(KEY_IDLE_DELAY_SEC, CompanionProfile.DEFAULT_IDLE_DELAY_SEC);
        Map<String, String> favoriteOutfits = CompanionProfile.parseFavoriteOutfitsJson(
                in.getStringOr(KEY_FAVORITE_OUTFITS_JSON, CompanionProfile.EMPTY_FAVORITE_OUTFITS_JSON)
        );
        CompanionProfile.VoiceProfile voiceProfile = CompanionProfile.VoiceProfile.parse(
                in.getStringOr(KEY_VOICE_PROFILE_JSON, CompanionProfile.DEFAULT_VOICE_PROFILE_JSON)
        );

        applyProfile(new CompanionProfile(
                profileId, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson,
                autoEmotes, autoIdlePose, idleDelaySec, favoriteOutfits, voiceProfile
        ));

        setStatusText(in.getStringOr(KEY_STATUS_TEXT, "Idle"));
        setActiveTask(in.getStringOr(KEY_ACTIVE_TASK, ""));
        this.lastMessage = in.getStringOr(KEY_LAST_MESSAGE, "");
        setFoodLevel(in.getIntOr(KEY_FOOD_LEVEL, MAX_FOOD_LEVEL));
        this.saturation = Math.max(0.0F, Math.min(20.0F, in.getFloatOr(KEY_SATURATION, 5.0F)));
        this.exhaustion = Math.max(0.0F, in.getFloatOr(KEY_EXHAUSTION, 0.0F));
        setCrouchingFlag(in.getBooleanOr(KEY_CROUCHING, false));
        this.muted = in.getBooleanOr(KEY_MUTED, false);

        in.child(KEY_INVENTORY).ifPresent(inventory::load);
        syncEquipmentFromInventory();
    }

    /**
     * Applies a {@link CompanionProfile} to this entity and updates all synced metadata fields.
     */
    public void applyProfile(CompanionProfile newProfile) {
        CompanionProfile safe = newProfile != null ? newProfile : CompanionProfile.defaultPreset();
        this.profile = safe;
        setCompanionName(safe.name());
        setRole(safe.role());
        setSkinId(safe.skinId());
        setSlim(safe.slim());
        setAiMode(safe.aiMode());
        setOwnerUuidStr(safe.ownerUuid());
        setFbxModel(safe.fbxModel());
        setFbxPose(safe.fbxPose());
        setFbxMenuJson(safe.fbxMenuJson());
        setFbxGoGoLocoJson(safe.fbxGoGoLocoJson());
        setAutoEmotes(safe.autoEmotes());
        setAutoIdlePose(safe.autoIdlePose());
        setIdleDelaySec(safe.idleDelaySec());
        setFavoriteOutfits(safe.favoriteOutfits());
        setVoiceProfile(safe.voiceProfile());
        setCustomName(Component.literal(safe.name()));
        setCustomNameVisible(true);
    }

    public CompanionProfile getProfile() {
        return profile;
    }

    public CompanionInventory getInventory() {
        return inventory;
    }

    public CompanionFakePlayerBridge getFakePlayerBridge() {
        CompanionFakePlayerBridge bridge = this.fakePlayerBridge;
        if (bridge == null) {
            synchronized (this) {
                bridge = this.fakePlayerBridge;
                if (bridge == null) {
                    bridge = new CompanionFakePlayerBridge(getUUID(), getCompanionName());
                    this.fakePlayerBridge = bridge;
                }
            }
        }
        return bridge;
    }

    /**
     * Mirrors mainhand, offhand, and armor from {@link CompanionInventory} onto entity equipment
     * slots so vanilla rendering and protection calculations stay in sync.
     */
    public void syncEquipmentFromInventory() {
        setItemSlot(EquipmentSlot.MAINHAND, inventory.getMainHand().copy());
        setItemSlot(EquipmentSlot.OFFHAND, inventory.getOffHand().copy());
        setItemSlot(EquipmentSlot.HEAD, inventory.getArmor(EquipmentSlot.HEAD).copy());
        setItemSlot(EquipmentSlot.CHEST, inventory.getArmor(EquipmentSlot.CHEST).copy());
        setItemSlot(EquipmentSlot.LEGS, inventory.getArmor(EquipmentSlot.LEGS).copy());
        setItemSlot(EquipmentSlot.FEET, inventory.getArmor(EquipmentSlot.FEET).copy());
    }

    public void setTickHook(Consumer<OalgoCompanionEntity> hook) {
        this.tickHook = hook;
    }

    public boolean tryAutoEat() {
        int slot = inventory.findFoodSlot();
        if (slot < 0) {
            return false;
        }
        ItemStack stack = inventory.getItem(slot);
        FoodProperties food = stack.get(DataComponents.FOOD);
        if (food == null || food.nutrition() <= 0) {
            return false;
        }
        int newFood = Math.min(MAX_FOOD_LEVEL, getFoodLevel() + food.nutrition());
        float newSat = Math.min((float) newFood, saturation + food.nutrition() * food.saturation() * 2.0F);
        setFoodLevel(newFood);
        this.saturation = newSat;
        inventory.removeItem(slot, 1);
        syncEquipmentFromInventory();
        level().playSound(null, getX(), getY(), getZ(),
                SoundEvents.GENERIC_EAT, SoundSource.NEUTRAL, 0.6F, 1.0F);
        return true;
    }

    public void sayToNearby(String message) {
        if (message == null || message.isBlank()) {
            return;
        }
        String trimmed = message.trim();
        this.lastMessage = trimmed.length() > 256 ? trimmed.substring(0, 256) : trimmed;
        if (!(level() instanceof ServerLevel serverLevel)) {
            return;
        }
        Component line = Component.literal("[" + getCompanionName() + "] " + this.lastMessage);
        double maxDistSq = SAY_BROADCAST_RADIUS * SAY_BROADCAST_RADIUS;
        for (ServerPlayer player : serverLevel.getServer().getPlayerList().getPlayers()) {
            boolean sameDim = player.level().dimension().equals(serverLevel.dimension());
            if ((sameDim && player.distanceToSqr(this) <= maxDistSq) || isOwner(player)) {
                player.sendSystemMessage(line);
            }
        }
        JsonObject event = new JsonObject();
        event.addProperty("companionUuid", getStringUUID());
        event.addProperty("companionName", getCompanionName());
        event.addProperty("message", this.lastMessage);
        event.addProperty("ownerUuid", getOwnerUuidStr());
        CompanionManager.publishEvent("companion.say", event);
    }

    // ---- SynchedEntityData getters/setters ----

    public String getCompanionName() {
        return entityData.get(DATA_COMPANION_NAME);
    }

    public long getLastGiftTimeMs() {
        return lastGiftTimeMs;
    }

    public void setCompanionName(String name) {
        String safe = (name == null || name.isBlank()) ? "Companion" : name.trim();
        if (safe.length() > 32) {
            safe = safe.substring(0, 32);
        }
        entityData.set(DATA_COMPANION_NAME, safe);
        this.profile = this.profile.withName(safe);
        setCustomName(Component.literal(safe));
    }

    public String getRole() {
        return entityData.get(DATA_ROLE);
    }

    public void setRole(String role) {
        String norm = CompanionProfile.normalizeRole(role);
        entityData.set(DATA_ROLE, norm);
        this.profile = this.profile.withRole(norm);
    }

    public String getSkinId() {
        return entityData.get(DATA_SKIN_ID);
    }

    public void setSkinId(String skinId) {
        String norm = CompanionProfile.normalizeSkinId(skinId);
        entityData.set(DATA_SKIN_ID, norm);
        this.profile = this.profile.withSkin(norm, isSlim());
    }

    public boolean isSlim() {
        return entityData.get(DATA_SLIM);
    }

    public void setSlim(boolean slim) {
        entityData.set(DATA_SLIM, slim);
        this.profile = this.profile.withSkin(getSkinId(), slim);
    }

    public String getStatusText() {
        return entityData.get(DATA_STATUS_TEXT);
    }

    public void setStatusText(String status) {
        String safe = status == null ? "" : status.trim();
        if (safe.length() > 80) {
            safe = safe.substring(0, 80);
        }
        entityData.set(DATA_STATUS_TEXT, safe);
    }

    public String getActiveTask() {
        return entityData.get(DATA_ACTIVE_TASK);
    }

    public void setActiveTask(String task) {
        String safe = task == null ? "" : task.trim();
        if (safe.length() > 80) {
            safe = safe.substring(0, 80);
        }
        entityData.set(DATA_ACTIVE_TASK, safe);
    }

    public String getAiMode() {
        return entityData.get(DATA_AI_MODE);
    }

    public void setAiMode(String aiMode) {
        String norm = CompanionProfile.normalizeAiMode(aiMode);
        entityData.set(DATA_AI_MODE, norm);
        this.profile = this.profile.withAiMode(norm);
    }

    public String getOwnerUuidStr() {
        return entityData.get(DATA_OWNER_UUID);
    }

    public void setOwnerUuidStr(String ownerUuid) {
        String safe = ownerUuid == null ? "" : ownerUuid.trim();
        entityData.set(DATA_OWNER_UUID, safe);
        this.profile = this.profile.withOwner(safe, this.profile.ownerName());
    }

    public UUID getOwnerUuid() {
        return CompanionProfile.parseOwnerUuid(getOwnerUuidStr()).orElse(null);
    }

    public Optional<ServerPlayer> findOnlineOwner() {
        UUID owner = getOwnerUuid();
        if (owner == null || !(level() instanceof ServerLevel sl)) {
            return Optional.empty();
        }
        return Optional.ofNullable(sl.getServer().getPlayerList().getPlayer(owner));
    }

    public boolean isOwner(Entity entity) {
        return entity != null && isOwner(entity.getUUID());
    }

    public boolean isOwner(UUID uuid) {
        if (uuid == null) {
            return false;
        }
        UUID owner = getOwnerUuid();
        return owner != null && owner.equals(uuid);
    }

    public int getFoodLevel() {
        return entityData.get(DATA_FOOD_LEVEL);
    }

    public void setFoodLevel(int level) {
        int clamped = Math.max(0, Math.min(MAX_FOOD_LEVEL, level));
        entityData.set(DATA_FOOD_LEVEL, clamped);
    }

    public float getSaturation() {
        return saturation;
    }

    public void setSaturation(float value) {
        this.saturation = Math.max(0.0F, Math.min(20.0F, value));
    }

    public boolean isCrouchingFlag() {
        return entityData.get(DATA_CROUCHING);
    }

    public void setCrouchingFlag(boolean crouching) {
        entityData.set(DATA_CROUCHING, crouching);
        setShiftKeyDown(crouching);
        setPose(crouchPose(crouching));
    }

    private static Pose crouchPose(boolean crouching) {
        return crouching ? Pose.CROUCHING : Pose.STANDING;
    }

    public boolean isSpeaking() {
        return entityData.get(DATA_SPEAKING);
    }

    public void setSpeaking(boolean speaking) {
        entityData.set(DATA_SPEAKING, speaking);
        if (!speaking) {
            setVoiceAmplitude(-1.0F);
        }
    }

    public float getVoiceAmplitude() {
        return entityData.get(DATA_VOICE_AMPLITUDE);
    }

    public void setVoiceAmplitude(float amplitude) {
        float safe = Float.isFinite(amplitude)
                ? (amplitude < 0.0F ? -1.0F : Math.max(0.0F, Math.min(1.0F, amplitude)))
                : -1.0F;
        if (Math.abs(entityData.get(DATA_VOICE_AMPLITUDE) - safe) > 1e-4F) {
            entityData.set(DATA_VOICE_AMPLITUDE, safe);
        }
    }

    public boolean isVoiceHearing() {
        return entityData.get(DATA_VOICE_HEARING);
    }

    public void setVoiceHearing(boolean hearing) {
        entityData.set(DATA_VOICE_HEARING, hearing);
        if (!hearing) {
            voiceHearingTimerTicks = 0;
        }
    }

    /**
     * Marks this companion as actively hearing voice input for {@code durationTicks} ticks.
     */
    public void pulseVoiceHearing(int durationTicks) {
        entityData.set(DATA_VOICE_HEARING, true);
        voiceHearingTimerTicks = Math.max(voiceHearingTimerTicks, Math.max(10, durationTicks));
    }

    public String getLastMessage() {
        return lastMessage;
    }

    public void setLastMessage(String message) {
        String safe = message == null ? "" : message.trim();
        this.lastMessage = safe.length() > 256 ? safe.substring(0, 256) : safe;
    }

    public boolean isMuted() {
        return muted;
    }

    public void setMuted(boolean muted) {
        this.muted = muted;
    }

    public String getFbxModel() {
        return entityData.get(DATA_FBX_MODEL);
    }

    public void setFbxModel(String fbxModel) {
        String norm = CompanionProfile.normalizeFbxModel(fbxModel);
        entityData.set(DATA_FBX_MODEL, norm);
        this.profile = this.profile.withFbxModel(norm);
    }

    public String getFbxPose() {
        return entityData.get(DATA_FBX_POSE);
    }

    public void setFbxPose(String fbxPose) {
        String norm = CompanionProfile.normalizeFbxPose(fbxPose);
        entityData.set(DATA_FBX_POSE, norm);
        this.profile = this.profile.withFbxPose(norm);
        if (!norm.isEmpty()) {
            this.autoStandGraceTicks = AUTO_STAND_GRACE_TICKS;
        }
    }

    public String getFbxMenuJson() {
        return entityData.get(DATA_FBX_MENU_JSON);
    }

    public void setFbxMenuJson(String fbxMenuJson) {
        String norm = CompanionProfile.normalizeFbxMenuJson(fbxMenuJson);
        entityData.set(DATA_FBX_MENU_JSON, norm);
        this.profile = this.profile.withFbxMenuJson(norm);
    }

    public void setFbxMenuValue(String togglePath, float value) {
        String updated = CompanionProfile.withFbxMenuOverride(getFbxMenuJson(), togglePath, value);
        setFbxMenuJson(updated);
    }

    public void setFbxMenuOverridesBatch(Map<String, Float> overrides) {
        String updated = CompanionProfile.withFbxMenuOverridesBatch(getFbxMenuJson(), overrides);
        setFbxMenuJson(updated);
    }

    public void replaceFbxMenuOverrides(Map<String, Float> overrides) {
        setFbxMenuJson(CompanionProfile.serializeFbxMenuOverrides(overrides));
    }

    public void clearFbxMenuOverrides() {
        setFbxMenuJson(CompanionProfile.EMPTY_FBX_MENU_JSON);
    }

    public Map<String, Float> getFbxMenuOverrides() {
        return CompanionProfile.parseFbxMenuOverrides(getFbxMenuJson());
    }

    // ---- Synced GoGoLoco state ----

    public String getFbxGoGoLocoJson() {
        return entityData.get(DATA_FBX_GOGOLOCO_JSON);
    }

    public void setFbxGoGoLocoJson(String fbxGoGoLocoJson) {
        String norm = CompanionProfile.normalizeFbxGoGoLocoJson(fbxGoGoLocoJson);
        entityData.set(DATA_FBX_GOGOLOCO_JSON, norm);
        this.profile = this.profile.withFbxGoGoLocoJson(norm);
    }

    public CompanionProfile.GoGoLocoState getFbxGoGoLocoState() {
        return CompanionProfile.GoGoLocoState.parse(getFbxGoGoLocoJson());
    }

    public void setFbxGoGoLocoState(CompanionProfile.GoGoLocoState state) {
        CompanionProfile.GoGoLocoState safe = state != null ? state : CompanionProfile.GoGoLocoState.DEFAULT;
        setFbxGoGoLocoJson(safe.toJsonString());
    }

    public void setFbxGoGoLoco(String pose, float heightOffset, boolean poseLock, boolean autoStand) {
        setFbxPose(pose != null ? pose : "");
        setFbxGoGoLocoState(new CompanionProfile.GoGoLocoState(heightOffset, poseLock, autoStand));
    }

    /**
     * Atomically updates GoGoLoco pose and options. Any {@code null} argument preserves the
     * companion's existing value for that field.
     */
    public void setFbxGoGoLoco(String pose, Float heightOffset, Boolean poseLock, Boolean autoStand) {
        if (pose != null) {
            setFbxPose(pose);
        }
        CompanionProfile.GoGoLocoState cur = getFbxGoGoLocoState();
        float nextHeight = heightOffset != null ? heightOffset : cur.heightOffset();
        boolean nextLock = poseLock != null ? poseLock : cur.poseLock();
        boolean nextAutoStand = autoStand != null ? autoStand : cur.autoStand();
        setFbxGoGoLocoState(new CompanionProfile.GoGoLocoState(nextHeight, nextLock, nextAutoStand));
    }

    public float getFbxGoGoLocoHeightOffset() {
        return getFbxGoGoLocoState().heightOffset();
    }

    public float getFbxHeightOffset() {
        return getFbxGoGoLocoHeightOffset();
    }

    public void setFbxGoGoLocoHeightOffset(float heightOffset) {
        setFbxGoGoLocoState(getFbxGoGoLocoState().withHeightOffset(heightOffset));
    }

    public void setFbxHeightOffset(float heightOffset) {
        setFbxGoGoLocoHeightOffset(heightOffset);
    }

    public boolean isFbxGoGoLocoPoseLock() {
        return getFbxGoGoLocoState().poseLock();
    }

    public boolean isFbxPoseLock() {
        return isFbxGoGoLocoPoseLock();
    }

    public void setFbxGoGoLocoPoseLock(boolean poseLock) {
        setFbxGoGoLocoState(getFbxGoGoLocoState().withPoseLock(poseLock));
    }

    public void setFbxPoseLock(boolean poseLock) {
        setFbxGoGoLocoPoseLock(poseLock);
    }

    public boolean isFbxGoGoLocoAutoStand() {
        return getFbxGoGoLocoState().autoStand();
    }

    public boolean isFbxAutoStand() {
        return isFbxGoGoLocoAutoStand();
    }

    public void setFbxGoGoLocoAutoStand(boolean autoStand) {
        setFbxGoGoLocoState(getFbxGoGoLocoState().withAutoStand(autoStand));
    }

    public void setFbxAutoStand(boolean autoStand) {
        setFbxGoGoLocoAutoStand(autoStand);
    }

    // ---- Synced Auto-Emote, Auto-Idle Pose & Favorite Outfits ----

    public boolean isAutoEmotes() {
        return entityData.get(DATA_AUTO_EMOTES);
    }

    public void setAutoEmotes(boolean enabled) {
        entityData.set(DATA_AUTO_EMOTES, enabled);
        this.profile = this.profile.withAutoEmotes(enabled);
    }

    public boolean isAutoIdlePose() {
        return entityData.get(DATA_AUTO_IDLE_POSE);
    }

    public void setAutoIdlePose(boolean enabled) {
        entityData.set(DATA_AUTO_IDLE_POSE, enabled);
        this.profile = this.profile.withAutoIdlePose(enabled);
    }

    public int getIdleDelaySec() {
        return entityData.get(DATA_IDLE_DELAY_SEC);
    }

    public void setIdleDelaySec(int delaySec) {
        int clamped = CompanionProfile.clampIdleDelaySec(delaySec);
        entityData.set(DATA_IDLE_DELAY_SEC, clamped);
        this.profile = this.profile.withIdleDelaySec(clamped);
    }

    public String getFavoriteOutfitsJson() {
        return entityData.get(DATA_FAVORITE_OUTFITS_JSON);
    }

    public void setFavoriteOutfitsJson(String json) {
        Map<String, String> parsed = CompanionProfile.parseFavoriteOutfitsJson(json);
        setFavoriteOutfits(parsed);
    }

    public Map<String, String> getFavoriteOutfits() {
        return CompanionProfile.parseFavoriteOutfitsJson(getFavoriteOutfitsJson());
    }

    public void setFavoriteOutfits(Map<String, String> outfits) {
        Map<String, String> norm = CompanionProfile.normalizeFavoriteOutfits(outfits);
        String serialized = CompanionProfile.serializeFavoriteOutfitsJson(norm);
        entityData.set(DATA_FAVORITE_OUTFITS_JSON, serialized);
        this.profile = this.profile.withFavoriteOutfits(norm);
    }

    public Optional<String> getFavoriteOutfit(String slot) {
        String normSlot = CompanionProfile.normalizeFavoriteSlot(slot);
        if (normSlot.isEmpty()) {
            return Optional.empty();
        }
        return Optional.ofNullable(getFavoriteOutfits().get(normSlot));
    }

    public boolean putFavoriteOutfit(String slot, String snapshotJson) {
        String normSlot = CompanionProfile.normalizeFavoriteSlot(slot);
        String normSnap = CompanionProfile.normalizeFavoriteSnapshotJson(snapshotJson);
        if (normSlot.isEmpty() || normSnap.isEmpty()) {
            return false;
        }
        CompanionProfile updated = this.profile.withFavoriteOutfit(normSlot, normSnap);
        if (!updated.favoriteOutfits().containsKey(normSlot)) {
            return false;
        }
        setFavoriteOutfits(updated.favoriteOutfits());
        return true;
    }

    public boolean removeFavoriteOutfit(String slot) {
        String normSlot = CompanionProfile.normalizeFavoriteSlot(slot);
        if (normSlot.isEmpty() || !getFavoriteOutfits().containsKey(normSlot)) {
            return false;
        }
        CompanionProfile updated = this.profile.withoutFavoriteOutfit(normSlot);
        setFavoriteOutfits(updated.favoriteOutfits());
        return true;
    }

    /**
     * Serializes this companion's current FBX model, Outfit Set, menu overrides, pose, and GoGoLoco
     * state into a canonical favorite outfit snapshot JSON string.
     */
    public String buildCurrentFavoriteOutfitSnapshotJson(String activeOutfitSet) {
        return CompanionProfile.buildFavoriteOutfitSnapshotJson(
                getFbxModel(),
                activeOutfitSet,
                getFbxMenuOverrides(),
                getFbxPose(),
                getFbxGoGoLocoState()
        );
    }

    // ---- Synced Per-Companion VoiceProfile ----

    public String getVoiceProfileJson() {
        return entityData.get(DATA_VOICE_PROFILE_JSON);
    }

    public void setVoiceProfileJson(String json) {
        setVoiceProfile(CompanionProfile.VoiceProfile.parse(json));
    }

    public CompanionProfile.VoiceProfile getVoiceProfile() {
        return CompanionProfile.VoiceProfile.parse(getVoiceProfileJson());
    }

    public void setVoiceProfile(CompanionProfile.VoiceProfile nextProfile) {
        CompanionProfile.VoiceProfile safe = nextProfile != null
                ? nextProfile : CompanionProfile.VoiceProfile.DEFAULT;
        entityData.set(DATA_VOICE_PROFILE_JSON, safe.toJsonString());
        this.profile = this.profile.withVoiceProfile(safe);
    }

    public boolean isBargeInEnabled() {
        return getVoiceProfile().bargeInEnabled();
    }

    public void setBargeInEnabled(boolean enabled) {
        setVoiceProfile(getVoiceProfile().withBargeInEnabled(enabled));
    }

    public float getVoiceVolume() {
        return getVoiceProfile().voiceVolume();
    }

    /**
     * Serializes full companion vitals, pose, inventory summary, task, voice flags, owner, and
     * dimension into a JSON snapshot for RPC, roster sync, HUD, and Web Console consumers.
     */
    public JsonObject toSnapshotJson() {
        JsonObject o = new JsonObject();
        o.addProperty("uuid", getStringUUID());
        o.addProperty("profileId", profile.id());
        o.addProperty("name", getCompanionName());
        o.addProperty("role", getRole());
        o.addProperty("skinId", getSkinId());
        o.addProperty("slim", isSlim());
        o.addProperty("aiMode", getAiMode());
        o.addProperty("autoChat", profile.autoChat());
        o.addProperty("voiceEnabled", profile.voiceEnabled());
        o.addProperty("muted", muted);
        o.addProperty("personality", profile.personality());

        o.addProperty("ownerUuid", getOwnerUuidStr());
        o.addProperty("ownerName", profile.ownerName());
        o.addProperty("dimension", level().dimension().identifier().toString());

        o.addProperty("x", getX());
        o.addProperty("y", getY());
        o.addProperty("z", getZ());
        o.addProperty("yaw", getYRot());
        o.addProperty("pitch", getXRot());
        o.addProperty("headYaw", getYHeadRot());

        Vec3 vel = getDeltaMovement();
        JsonObject velObj = new JsonObject();
        velObj.addProperty("x", vel.x);
        velObj.addProperty("y", vel.y);
        velObj.addProperty("z", vel.z);
        o.add("velocity", velObj);

        o.addProperty("hp", getHealth());
        o.addProperty("maxHp", getMaxHealth());
        o.addProperty("food", getFoodLevel());
        o.addProperty("maxFood", MAX_FOOD_LEVEL);
        o.addProperty("saturation", saturation);
        o.addProperty("air", getAirSupply());
        o.addProperty("maxAir", getMaxAirSupply());
        o.addProperty("onGround", onGround());
        o.addProperty("inWater", isInWater());
        o.addProperty("alive", isAlive());

        o.addProperty("pose", getPose().getSerializedName());
        o.addProperty("crouching", isCrouchingFlag());
        o.addProperty("statusText", getStatusText());
        o.addProperty("activeTask", getActiveTask());
        o.addProperty("lastMessage", lastMessage);
        o.addProperty("speaking", isSpeaking());
        o.addProperty("voiceHearing", isVoiceHearing());
        o.addProperty("voiceAmplitude", getVoiceAmplitude());
        o.addProperty("fbxModel", getFbxModel());
        o.addProperty("fbxPose", getFbxPose());
        o.addProperty("fbxMenuJson", getFbxMenuJson());
        JsonObject fbxMenuObj = new JsonObject();
        for (Map.Entry<String, Float> entry : getFbxMenuOverrides().entrySet()) {
            fbxMenuObj.addProperty(entry.getKey(), entry.getValue());
        }
        o.add("fbxMenu", fbxMenuObj);
        o.addProperty("fbxGoGoLocoJson", getFbxGoGoLocoJson());
        o.add("fbxGoGoLoco", getFbxGoGoLocoState().toJson());

        o.addProperty("autoEmotes", isAutoEmotes());
        o.addProperty("autoIdlePose", isAutoIdlePose());
        o.addProperty("idleDelaySec", getIdleDelaySec());
        o.addProperty("favoriteOutfitsJson", getFavoriteOutfitsJson());
        Map<String, String> favs = getFavoriteOutfits();
        JsonObject favObj = new JsonObject();
        JsonArray favSlots = new JsonArray();
        for (Map.Entry<String, String> entry : favs.entrySet()) {
            favObj.addProperty(entry.getKey(), entry.getValue());
            favSlots.add(entry.getKey());
        }
        o.add("favoriteOutfits", favObj);
        o.add("favoriteOutfitSlots", favSlots);

        CompanionProfile.VoiceProfile vp = getVoiceProfile();
        o.addProperty("voiceProfileJson", vp.toJsonString());
        o.add("voiceProfile", vp.toJson());
        o.addProperty("bargeInEnabled", vp.bargeInEnabled());

        o.add("inventory", inventory.toSummaryJson());
        return o;
    }

    private static String itemIdOf(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return "";
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return key != null ? key.toString() : "";
    }
}
