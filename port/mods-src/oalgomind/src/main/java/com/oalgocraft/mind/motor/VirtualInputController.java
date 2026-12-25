package com.oalgocraft.mind.motor;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.Locale;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Supplier;
import net.minecraft.client.Minecraft;
import net.minecraft.client.player.ClientInput;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.network.protocol.game.ServerboundPlayerActionPacket;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.player.Input;
import net.minecraft.world.item.component.SwingAnimation;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec2;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.client.event.MovementInputUpdateEvent;
import net.neoforged.neoforge.common.NeoForge;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Client-side virtual movement and action controller for Minecraft 26.4 / NeoForge 26.4.
 *
 * <p>Drives {@link MovementInputUpdateEvent} directly by replacing {@link ClientInput#keyPresses}
 * with a synthetic {@link Input} record and updating {@code ClientInput.moveVector} via cached
 * reflection, so movement works even when the game window is unfocused.
 *
 * <p>Note on sneak scaling (verified via {@code javap} on MC 26.4):
 * {@code KeyboardInput.tick()} writes an unscaled normalized {@link Vec2} into {@code moveVector},
 * and {@code LocalPlayer.applyInput()} subsequently runs {@code modifyInput(Vec2)} which applies
 * {@code 0.98f}, item-use slowdown, and {@code Attributes.SNEAKING_SPEED} (default {@code 0.3f}).
 * We therefore keep {@code moveVector} unscaled when {@code shift=true} to avoid double-scaling
 * sneak speed down to {@code 0.09x}.
 */
public final class VirtualInputController {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.input");
    private static final int DEFAULT_MOVE_TICKS = 20;
    private static final int MAX_DURATION_TICKS = 12_000;
    private static final long MAIN_THREAD_TIMEOUT_MS = 3_000L;

    private static final Field MOVE_VECTOR_FIELD = resolveMoveVectorField();
    private static final Method START_ATTACK_METHOD = resolveMinecraftMethod("startAttack");
    private static final Method START_USE_ITEM_METHOD = resolveMinecraftMethod("startUseItem");
    private static final Method CONTINUE_ATTACK_METHOD = resolveMinecraftMethod("continueAttack", boolean.class);

    private final Object stateLock = new Object();
    private final AtomicBoolean registered = new AtomicBoolean(false);

    // Protected by stateLock
    private MovementState movement = MovementState.INACTIVE;
    private int attackTicksRemaining = 0; // >0 timed hold, -1 hold until stopped, 0 inactive
    private boolean attackStartPending = false;
    private int useTicksRemaining = 0;    // >0 timed hold, -1 hold until stopped, 0 inactive
    private boolean useStartPending = false;
    private boolean sprintToggle = false;
    private int jumpTapTicksRemaining = 0;

    // Only mutated on the client thread
    private boolean virtualAttackKeyHeld = false;
    private boolean virtualUseKeyHeld = false;

    /**
     * Immutable snapshot of the active virtual movement override.
     *
     * @param remainingTicks {@code >0} countdown ticks, {@code -1} hold until stopped, {@code 0} inactive.
     * @param analogForward  optional explicit forward impulse ({@link Float#NaN} to derive from booleans).
     * @param analogStrafe   optional explicit strafe impulse ({@link Float#NaN} to derive from booleans).
     */
    public record MovementState(
            boolean active,
            boolean forward,
            boolean backward,
            boolean left,
            boolean right,
            boolean jump,
            boolean sneak,
            boolean sprint,
            float analogForward,
            float analogStrafe,
            int remainingTicks
    ) {
        public static final MovementState INACTIVE = new MovementState(
                false, false, false, false, false, false, false, false,
                Float.NaN, Float.NaN, 0
        );
    }

    public VirtualInputController() {
    }

    /**
     * Idempotently registers this service, its RPC handlers, and NeoForge client event listeners.
     */
    public void register() {
        if (!registered.compareAndSet(false, true)) {
            return;
        }
        MindContext ctx = MindContext.get();
        ctx.registerService(VirtualInputController.class, this);
        registerRpcs(ctx);
        NeoForge.EVENT_BUS.register(this);
        LOG.info("[oalgomind] VirtualInputController registered (moveVectorField={})",
                MOVE_VECTOR_FIELD != null ? MOVE_VECTOR_FIELD.getName() : "missing");
    }

    /**
     * Unregisters event listeners and releases all virtual inputs and held keys.
     */
    public void unregister() {
        if (!registered.compareAndSet(true, false)) {
            return;
        }
        try {
            NeoForge.EVENT_BUS.unregister(this);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] Failed to unregister VirtualInputController: {}", t.toString());
        }
        stop();
    }

    public void registerRpcs(MindContext ctx) {
        if (ctx == null) {
            return;
        }
        ctx.registerRpc("input.set", this::handleInputSet);
        ctx.registerRpc("input.move", this::handleInputMove);
        ctx.registerRpc("input.stop", this::handleInputStop);
        ctx.registerRpc("input.hotbar", this::handleInputHotbar);
        ctx.registerRpc("input.action", this::handleInputAction);
    }

    // ------------------------------------------------------------------
    // Pure helpers (unit-testable without booting Minecraft)
    // ------------------------------------------------------------------

    public static float calculateImpulse(boolean positive, boolean negative) {
        if (positive == negative) {
            return 0.0f;
        }
        return positive ? 1.0f : -1.0f;
    }

    /**
     * Computes the unscaled normalized {@link Vec2} matching MC 26.4 {@code KeyboardInput.tick()}.
     * In Minecraft, {@code x} is strafe ({@code left=+1, right=-1}) and {@code y} is forward
     * ({@code forward=+1, backward=-1}).
     */
    public static Vec2 computeMoveVector(boolean forward, boolean backward, boolean left, boolean right) {
        float fwd = calculateImpulse(forward, backward);
        float strafe = calculateImpulse(left, right);
        if (fwd == 0.0f && strafe == 0.0f) {
            return Vec2.ZERO;
        }
        return new Vec2(strafe, fwd).normalized();
    }

    public static Vec2 computeMoveVector(
            boolean forward, boolean backward, boolean left, boolean right,
            float analogForward, float analogStrafe) {
        float fwd = Float.isFinite(analogForward) ? clampUnit(analogForward) : calculateImpulse(forward, backward);
        float strafe = Float.isFinite(analogStrafe) ? clampUnit(analogStrafe) : calculateImpulse(left, right);
        if (fwd == 0.0f && strafe == 0.0f) {
            return Vec2.ZERO;
        }
        Vec2 raw = new Vec2(strafe, fwd);
        if (Float.isFinite(analogForward) || Float.isFinite(analogStrafe)) {
            return raw.lengthSquared() > 1.0f ? raw.normalized() : raw;
        }
        return raw.normalized();
    }

    // ------------------------------------------------------------------
    // Programmatic motor API (thread-safe; callable by NavigationTask / Combat / Survival)
    // ------------------------------------------------------------------

    public void setMovement(
            boolean forward, boolean backward, boolean left, boolean right,
            boolean jump, boolean sneak, boolean sprint, int durationTicks) {
        setMovement(forward, backward, left, right, jump, sneak, sprint,
                Float.NaN, Float.NaN, durationTicks);
    }

    public void setMovement(
            boolean forward, boolean backward, boolean left, boolean right,
            boolean jump, boolean sneak, boolean sprint,
            float analogForward, float analogStrafe, int durationTicks) {
        int ticks = normalizeDurationTicks(durationTicks);
        synchronized (stateLock) {
            this.movement = new MovementState(
                    true, forward, backward, left, right, jump, sneak, sprint,
                    analogForward, analogStrafe, ticks
            );
        }
    }

    public void clearMovement() {
        synchronized (stateLock) {
            this.movement = MovementState.INACTIVE;
            this.jumpTapTicksRemaining = 0;
        }
    }

    public MovementState getMovementState() {
        synchronized (stateLock) {
            return this.movement;
        }
    }

    public boolean isOverrideActive() {
        synchronized (stateLock) {
            return this.movement.active() || this.jumpTapTicksRemaining > 0
                    || this.sprintToggle || this.attackTicksRemaining != 0 || this.useTicksRemaining != 0;
        }
    }

    public void setSprintToggle(boolean enabled) {
        synchronized (stateLock) {
            this.sprintToggle = enabled;
        }
    }

    public boolean isSprintToggleEnabled() {
        synchronized (stateLock) {
            return this.sprintToggle;
        }
    }

    public void tapJump(int ticks) {
        int dur = Math.max(1, Math.min(40, ticks <= 0 ? 2 : ticks));
        synchronized (stateLock) {
            this.jumpTapTicksRemaining = Math.max(this.jumpTapTicksRemaining, dur);
        }
    }

    public void tapAttack() {
        holdAttack(1);
    }

    public void holdAttack(int durationTicks) {
        int ticks = normalizeDurationTicks(durationTicks);
        synchronized (stateLock) {
            this.attackTicksRemaining = ticks;
            this.attackStartPending = true;
        }
    }

    public void stopAttack() {
        synchronized (stateLock) {
            this.attackTicksRemaining = 0;
            this.attackStartPending = false;
        }
        Minecraft mc = getClientSafe();
        if (mc != null && mc.isSameThread()) {
            releaseAttackOnClientThread(mc);
        }
    }

    public void tapUse() {
        holdUse(1);
    }

    public void holdUse(int durationTicks) {
        int ticks = normalizeDurationTicks(durationTicks);
        synchronized (stateLock) {
            this.useTicksRemaining = ticks;
            this.useStartPending = true;
        }
    }

    public void stopUse() {
        synchronized (stateLock) {
            this.useTicksRemaining = 0;
            this.useStartPending = false;
        }
        Minecraft mc = getClientSafe();
        if (mc != null && mc.isSameThread()) {
            releaseUseOnClientThread(mc);
        }
    }

    /**
     * Clears all virtual movement, jump taps, sprint toggle, and held attack/use actions.
     */
    public void stop() {
        stopAll();
    }

    public void stopAll() {
        synchronized (stateLock) {
            this.movement = MovementState.INACTIVE;
            this.attackTicksRemaining = 0;
            this.attackStartPending = false;
            this.useTicksRemaining = 0;
            this.useStartPending = false;
            this.sprintToggle = false;
            this.jumpTapTicksRemaining = 0;
        }
        Minecraft mc = getClientSafe();
        if (mc != null) {
            if (mc.isSameThread()) {
                releaseAttackOnClientThread(mc);
                releaseUseOnClientThread(mc);
            } else {
                mc.execute(() -> {
                    releaseAttackOnClientThread(mc);
                    releaseUseOnClientThread(mc);
                });
            }
        }
    }

    public boolean selectHotbar(int slot) {
        Minecraft mc = getClientSafe();
        if (mc == null || mc.player == null || slot < 0 || slot > 8) {
            return false;
        }
        mc.player.getInventory().setSelectedSlot(slot);
        return true;
    }

    public boolean dropHeldItem(boolean dropAll) {
        Minecraft mc = getClientSafe();
        if (mc == null || mc.player == null || mc.gameMode == null) {
            return false;
        }
        mc.gameMode.dropItem(mc.player, dropAll);
        return true;
    }

    public boolean swapOffhand() {
        Minecraft mc = getClientSafe();
        if (mc == null || mc.player == null || mc.player.isSpectator() || mc.player.connection == null) {
            return false;
        }
        mc.player.connection.send(new ServerboundPlayerActionPacket(
                ServerboundPlayerActionPacket.Action.SWAP_ITEM_WITH_OFFHAND,
                BlockPos.ZERO,
                Direction.DOWN
        ));
        return true;
    }

    // ------------------------------------------------------------------
    // NeoForge Event Listeners
    // ------------------------------------------------------------------

    @SubscribeEvent
    public void onMovementInput(MovementInputUpdateEvent event) {
        Minecraft mc = getClientSafe();
        if (mc == null || mc.player == null || event.getEntity() != mc.player) {
            return;
        }
        MovementState snap;
        boolean jumpTap;
        boolean sprintToggled;
        synchronized (stateLock) {
            snap = this.movement;
            jumpTap = this.jumpTapTicksRemaining > 0;
            sprintToggled = this.sprintToggle;
        }

        if (!snap.active() && !jumpTap && !sprintToggled) {
            return;
        }

        ClientInput input = event.getInput();
        Input existing = input.keyPresses;

        boolean forward = snap.active() ? snap.forward() : existing.forward();
        boolean backward = snap.active() ? snap.backward() : existing.backward();
        boolean left = snap.active() ? snap.left() : existing.left();
        boolean right = snap.active() ? snap.right() : existing.right();
        boolean jump = (snap.active() && snap.jump()) || jumpTap || (!snap.active() && existing.jump());
        boolean sneak = snap.active() ? snap.sneak() : existing.shift();
        boolean sprint = (snap.active() && snap.sprint()) || (sprintToggled && forward && !sneak)
                || (!snap.active() && existing.sprint());

        // Set explicit analog flags if only analog axes were supplied
        if (snap.active() && Float.isFinite(snap.analogForward())) {
            forward = snap.analogForward() > 0.01f;
            backward = snap.analogForward() < -0.01f;
        }
        if (snap.active() && Float.isFinite(snap.analogStrafe())) {
            left = snap.analogStrafe() > 0.01f;
            right = snap.analogStrafe() < -0.01f;
        }

        input.keyPresses = new Input(forward, backward, left, right, jump, sneak, sprint);

        Vec2 moveVec;
        if (snap.active()) {
            moveVec = computeMoveVector(forward, backward, left, right, snap.analogForward(), snap.analogStrafe());
            applyMoveVector(input, moveVec);
        }
    }

    @SubscribeEvent
    public void onClientTick(ClientTickEvent.Post event) {
        Minecraft mc = getClientSafe();
        if (mc == null || mc.player == null || mc.level == null) {
            synchronized (stateLock) {
                if (movement.active() || attackTicksRemaining != 0 || useTicksRemaining != 0
                        || jumpTapTicksRemaining > 0 || sprintToggle) {
                    movement = MovementState.INACTIVE;
                    attackTicksRemaining = 0;
                    attackStartPending = false;
                    useTicksRemaining = 0;
                    useStartPending = false;
                    jumpTapTicksRemaining = 0;
                    sprintToggle = false;
                }
            }
            if (mc != null) {
                releaseVirtualKeyFlagsOnly(mc);
            }
            return;
        }

        boolean doAttack;
        boolean doAttackStart;
        boolean attackEnded = false;
        boolean doUse;
        boolean doUseStart;
        boolean useEnded = false;

        synchronized (stateLock) {
            if (movement.active() && movement.remainingTicks() > 0) {
                int next = movement.remainingTicks() - 1;
                if (next <= 0) {
                    movement = MovementState.INACTIVE;
                } else {
                    movement = new MovementState(
                            true,
                            movement.forward(), movement.backward(),
                            movement.left(), movement.right(),
                            movement.jump(), movement.sneak(), movement.sprint(),
                            movement.analogForward(), movement.analogStrafe(),
                            next
                    );
                }
            }

            if (jumpTapTicksRemaining > 0) {
                jumpTapTicksRemaining--;
            }

            if (attackTicksRemaining != 0) {
                doAttack = true;
                doAttackStart = attackStartPending;
                attackStartPending = false;
                if (attackTicksRemaining > 0) {
                    attackTicksRemaining--;
                    if (attackTicksRemaining == 0) {
                        attackEnded = true;
                    }
                }
            } else {
                doAttack = false;
                doAttackStart = false;
                if (virtualAttackKeyHeld) {
                    attackEnded = true;
                }
            }

            if (useTicksRemaining != 0) {
                doUse = true;
                doUseStart = useStartPending;
                useStartPending = false;
                if (useTicksRemaining > 0) {
                    useTicksRemaining--;
                    if (useTicksRemaining == 0) {
                        useEnded = true;
                    }
                }
            } else {
                doUse = false;
                doUseStart = false;
                if (virtualUseKeyHeld) {
                    useEnded = true;
                }
            }
        }

        if (doAttack) {
            if (mc.options != null && mc.options.keyAttack != null) {
                mc.options.keyAttack.setDown(true);
                virtualAttackKeyHeld = true;
            }
            if (doAttackStart) {
                triggerStartAttack(mc);
            } else {
                triggerContinueAttack(mc, true);
            }
            if (attackEnded) {
                releaseAttackOnClientThread(mc);
            }
        } else if (attackEnded) {
            releaseAttackOnClientThread(mc);
        }

        if (doUse) {
            if (mc.options != null && mc.options.keyUse != null) {
                mc.options.keyUse.setDown(true);
                virtualUseKeyHeld = true;
            }
            if (doUseStart || !mc.player.isUsingItem()) {
                triggerStartUseItem(mc);
            }
            if (useEnded) {
                releaseUseOnClientThread(mc);
            }
        } else if (useEnded) {
            releaseUseOnClientThread(mc);
        }
    }

    // ------------------------------------------------------------------
    // RPC Handlers
    // ------------------------------------------------------------------

    private JsonObject handleInputSet(JsonObject params) {
        if (params == null) {
            return JsonUtil.err("INVALID_PARAMS", "params required");
        }
        boolean forward = JsonUtil.getBool(params, "forward", false);
        boolean backward = JsonUtil.getBool(params, "backward", JsonUtil.getBool(params, "back", false));
        boolean left = JsonUtil.getBool(params, "left", false);
        boolean right = JsonUtil.getBool(params, "right", false);
        boolean jump = JsonUtil.getBool(params, "jump", false);
        boolean sneak = JsonUtil.getBool(params, "sneak", JsonUtil.getBool(params, "shift", false));
        boolean sprint = JsonUtil.getBool(params, "sprint", false);

        float analogFwd = params.has("moveForward") ? (float) JsonUtil.getDouble(params, "moveForward", Float.NaN) : Float.NaN;
        float analogStrafe = params.has("moveStrafe") ? (float) JsonUtil.getDouble(params, "moveStrafe", Float.NaN) : Float.NaN;

        int ticks = params.has("ticks")
                ? JsonUtil.getInt(params, "ticks", DEFAULT_MOVE_TICKS)
                : JsonUtil.getInt(params, "durationTicks", -1);

        return runOnClientThread(() -> {
            Minecraft mc = getClientSafe();
            if (mc == null || mc.player == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Player is not in a world");
            }
            setMovement(forward, backward, left, right, jump, sneak, sprint, analogFwd, analogStrafe, ticks);
            if (params.has("attack")) {
                if (JsonUtil.getBool(params, "attack", false)) {
                    holdAttack(ticks);
                } else {
                    stopAttack();
                }
            }
            if (params.has("use")) {
                if (JsonUtil.getBool(params, "use", false)) {
                    holdUse(ticks);
                } else {
                    stopUse();
                }
            }
            if (params.has("hotbar")) {
                int slot = JsonUtil.getInt(params, "hotbar", -1);
                if (slot < 0 || slot > 8) {
                    return JsonUtil.err("INVALID_SLOT", "hotbar slot must be 0..8");
                }
                mc.player.getInventory().setSelectedSlot(slot);
            }
            return buildStateResponse(ticks);
        });
    }

    private JsonObject handleInputMove(JsonObject params) {
        JsonObject p = params != null ? params : new JsonObject();
        String dir = JsonUtil.getString(p, "direction", "").toLowerCase(Locale.ROOT);
        if ("stop".equals(dir)) {
            return handleInputStop(p);
        }

        boolean forward = JsonUtil.getBool(p, "forward", "forward".equals(dir) || "w".equals(dir));
        boolean backward = JsonUtil.getBool(p, "backward",
                JsonUtil.getBool(p, "back", "back".equals(dir) || "backward".equals(dir) || "s".equals(dir)));
        boolean left = JsonUtil.getBool(p, "left", "left".equals(dir) || "a".equals(dir));
        boolean right = JsonUtil.getBool(p, "right", "right".equals(dir) || "d".equals(dir));
        boolean jump = JsonUtil.getBool(p, "jump", false);
        boolean sneak = JsonUtil.getBool(p, "sneak", JsonUtil.getBool(p, "shift", false));
        boolean sprint = JsonUtil.getBool(p, "sprint", false);

        int ticks = p.has("ticks")
                ? JsonUtil.getInt(p, "ticks", DEFAULT_MOVE_TICKS)
                : JsonUtil.getInt(p, "durationTicks", DEFAULT_MOVE_TICKS);

        return runOnClientThread(() -> {
            Minecraft mc = getClientSafe();
            if (mc == null || mc.player == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Player is not in a world");
            }
            setMovement(forward, backward, left, right, jump, sneak, sprint, ticks);
            return buildStateResponse(ticks);
        });
    }

    private JsonObject handleInputStop(JsonObject params) {
        stopAll();
        JsonObject res = JsonUtil.ok();
        res.addProperty("stopped", true);
        return res;
    }

    private JsonObject handleInputHotbar(JsonObject params) {
        if (params == null || !params.has("slot")) {
            return JsonUtil.err("INVALID_PARAMS", "slot (0..8) is required");
        }
        int slot = JsonUtil.getInt(params, "slot", -1);
        if (slot < 0 || slot > 8) {
            return JsonUtil.err("INVALID_SLOT", "slot must be between 0 and 8");
        }
        return runOnClientThread(() -> {
            Minecraft mc = getClientSafe();
            if (mc == null || mc.player == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Player is not in a world");
            }
            mc.player.getInventory().setSelectedSlot(slot);
            JsonObject res = JsonUtil.ok();
            res.addProperty("slot", slot);
            return res;
        });
    }

    private JsonObject handleInputAction(JsonObject params) {
        if (params == null || !params.has("action")) {
            return JsonUtil.err("INVALID_PARAMS", "action is required");
        }
        String action = JsonUtil.getString(params, "action", "").toLowerCase(Locale.ROOT);
        String mode = JsonUtil.getString(params, "mode", "tap").toLowerCase(Locale.ROOT);
        int ticks = params.has("ticks")
                ? JsonUtil.getInt(params, "ticks", 0)
                : JsonUtil.getInt(params, "durationTicks", 0);

        return runOnClientThread(() -> {
            Minecraft mc = getClientSafe();
            if (mc == null || mc.player == null || mc.gameMode == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Player is not in a world");
            }
            JsonObject res = JsonUtil.ok();
            res.addProperty("action", action);

            switch (action) {
                case "attack" -> {
                    if ("release".equals(mode) || "stop".equals(mode)) {
                        stopAttack();
                        res.addProperty("mode", "release");
                    } else if ("hold".equals(mode)) {
                        int holdTicks = ticks == 0 ? -1 : ticks;
                        holdAttack(holdTicks);
                        res.addProperty("mode", "hold");
                        res.addProperty("ticks", holdTicks);
                    } else {
                        int tapTicks = Math.max(1, ticks);
                        holdAttack(tapTicks);
                        res.addProperty("mode", "tap");
                        res.addProperty("ticks", tapTicks);
                    }
                }
                case "stop_attack" -> {
                    stopAttack();
                    res.addProperty("mode", "release");
                }
                case "use" -> {
                    if ("release".equals(mode) || "stop".equals(mode)) {
                        stopUse();
                        res.addProperty("mode", "release");
                    } else if ("hold".equals(mode)) {
                        int holdTicks = ticks == 0 ? -1 : ticks;
                        holdUse(holdTicks);
                        res.addProperty("mode", "hold");
                        res.addProperty("ticks", holdTicks);
                    } else {
                        int tapTicks = Math.max(1, ticks);
                        holdUse(tapTicks);
                        res.addProperty("mode", "tap");
                        res.addProperty("ticks", tapTicks);
                    }
                }
                case "stop_use" -> {
                    stopUse();
                    res.addProperty("mode", "release");
                }
                case "jump" -> {
                    int dur = ticks > 0 ? ticks : 2;
                    tapJump(dur);
                    res.addProperty("ticks", dur);
                }
                case "drop" -> {
                    boolean dropAll = JsonUtil.getBool(params, "all", JsonUtil.getBool(params, "dropAll", false));
                    boolean ok = dropHeldItem(dropAll);
                    if (!ok) {
                        return JsonUtil.err("DROP_FAILED", "Could not drop held item");
                    }
                    res.addProperty("dropAll", dropAll);
                }
                case "swap_offhand" -> {
                    boolean ok = swapOffhand();
                    if (!ok) {
                        return JsonUtil.err("SWAP_FAILED", "Could not swap offhand (spectator or no connection)");
                    }
                }
                case "sprint" -> {
                    boolean enabled = params.has("enabled")
                            ? JsonUtil.getBool(params, "enabled", true)
                            : !isSprintToggleEnabled();
                    setSprintToggle(enabled);
                    res.addProperty("enabled", enabled);
                }
                case "stop" -> {
                    stopAll();
                    res.addProperty("stopped", true);
                }
                default -> {
                    return JsonUtil.err("UNKNOWN_ACTION",
                            "Unsupported action: " + action + " (expected attack, use, jump, drop, swap_offhand, sprint, stop)");
                }
            }
            return res;
        });
    }

    private JsonObject buildStateResponse(int requestedTicks) {
        MovementState s = getMovementState();
        JsonObject res = JsonUtil.ok();
        res.addProperty("active", s.active());
        res.addProperty("forward", s.forward());
        res.addProperty("backward", s.backward());
        res.addProperty("left", s.left());
        res.addProperty("right", s.right());
        res.addProperty("jump", s.jump());
        res.addProperty("sneak", s.sneak());
        res.addProperty("sprint", s.sprint());
        res.addProperty("ticks", normalizeDurationTicks(requestedTicks));
        return res;
    }

    // ------------------------------------------------------------------
    // Low-level MC 26.4 helpers (focus-independent)
    // ------------------------------------------------------------------

    private void triggerStartAttack(Minecraft mc) {
        if (mc.player == null || mc.gameMode == null) {
            return;
        }
        if (START_ATTACK_METHOD != null) {
            try {
                START_ATTACK_METHOD.invoke(mc);
                return;
            } catch (Throwable t) {
                LOG.debug("[oalgomind] Minecraft.startAttack reflection failed, falling back: {}", t.toString());
            }
        }
        HitResult hit = mc.hitResult;
        if (hit == null || hit.getType() == HitResult.Type.MISS) {
            mc.player.swing(InteractionHand.MAIN_HAND, SwingAnimation.DEFAULT, true);
        } else if (hit instanceof EntityHitResult entityHit) {
            mc.gameMode.attack(mc.player, entityHit.getEntity());
            mc.player.swing(InteractionHand.MAIN_HAND, SwingAnimation.DEFAULT, true);
        } else if (hit instanceof BlockHitResult blockHit) {
            mc.gameMode.startDestroyBlock(blockHit.getBlockPos(), blockHit.getDirection());
            mc.player.swing(InteractionHand.MAIN_HAND, SwingAnimation.DEFAULT, true);
        }
    }

    private void triggerContinueAttack(Minecraft mc, boolean leftClickHeld) {
        if (mc.player == null || mc.gameMode == null) {
            return;
        }
        if (CONTINUE_ATTACK_METHOD != null) {
            try {
                CONTINUE_ATTACK_METHOD.invoke(mc, leftClickHeld);
                return;
            } catch (Throwable t) {
                LOG.debug("[oalgomind] Minecraft.continueAttack reflection failed, falling back: {}", t.toString());
            }
        }
        if (!leftClickHeld) {
            mc.gameMode.stopDestroyBlock();
            return;
        }
        if (mc.hitResult instanceof BlockHitResult blockHit && mc.hitResult.getType() == HitResult.Type.BLOCK) {
            if (mc.gameMode.continueDestroyBlock(blockHit.getBlockPos(), blockHit.getDirection())) {
                mc.player.swing(InteractionHand.MAIN_HAND, SwingAnimation.DEFAULT, true);
            }
        } else if (mc.gameMode.isDestroying()) {
            mc.gameMode.stopDestroyBlock();
        }
    }

    private void triggerStartUseItem(Minecraft mc) {
        LocalPlayer player = mc.player;
        if (player == null || mc.gameMode == null) {
            return;
        }
        if (START_USE_ITEM_METHOD != null) {
            try {
                START_USE_ITEM_METHOD.invoke(mc);
                return;
            } catch (Throwable t) {
                LOG.debug("[oalgomind] Minecraft.startUseItem reflection failed, falling back: {}", t.toString());
            }
        }
        HitResult hit = mc.hitResult;
        if (hit instanceof EntityHitResult entityHit && hit.getType() == HitResult.Type.ENTITY) {
            if (mc.gameMode.interact(player, entityHit.getEntity(), entityHit, InteractionHand.MAIN_HAND).consumesAction()) {
                return;
            }
        } else if (hit instanceof BlockHitResult blockHit && hit.getType() == HitResult.Type.BLOCK) {
            if (mc.gameMode.useItemOn(player, InteractionHand.MAIN_HAND, blockHit).consumesAction()) {
                return;
            }
        }
        mc.gameMode.useItem(player, InteractionHand.MAIN_HAND);
    }

    private void releaseAttackOnClientThread(Minecraft mc) {
        if (virtualAttackKeyHeld) {
            if (mc.options != null && mc.options.keyAttack != null) {
                mc.options.keyAttack.setDown(false);
            }
            virtualAttackKeyHeld = false;
            if (mc.player != null && mc.gameMode != null) {
                triggerContinueAttack(mc, false);
            }
        }
    }

    private void releaseUseOnClientThread(Minecraft mc) {
        if (virtualUseKeyHeld) {
            if (mc.options != null && mc.options.keyUse != null) {
                mc.options.keyUse.setDown(false);
            }
            virtualUseKeyHeld = false;
            if (mc.player != null && mc.gameMode != null && mc.player.isUsingItem()) {
                mc.gameMode.releaseUsingItem(mc.player);
            }
        }
    }

    private void releaseVirtualKeyFlagsOnly(Minecraft mc) {
        if (virtualAttackKeyHeld) {
            if (mc.options != null && mc.options.keyAttack != null) {
                mc.options.keyAttack.setDown(false);
            }
            virtualAttackKeyHeld = false;
        }
        if (virtualUseKeyHeld) {
            if (mc.options != null && mc.options.keyUse != null) {
                mc.options.keyUse.setDown(false);
            }
            virtualUseKeyHeld = false;
        }
    }

    private static void applyMoveVector(ClientInput input, Vec2 moveVec) {
        if (MOVE_VECTOR_FIELD == null || input == null) {
            return;
        }
        try {
            MOVE_VECTOR_FIELD.set(input, moveVec);
        } catch (Throwable t) {
            LOG.debug("[oalgomind] Failed to update ClientInput.moveVector: {}", t.toString());
        }
    }

    private static int normalizeDurationTicks(int durationTicks) {
        if (durationTicks < 0) {
            return -1;
        }
        if (durationTicks == 0) {
            return -1;
        }
        return Math.min(durationTicks, MAX_DURATION_TICKS);
    }

    private static float clampUnit(float v) {
        return Math.max(-1.0f, Math.min(1.0f, v));
    }

    private static Minecraft getClientSafe() {
        try {
            return Minecraft.getInstance();
        } catch (Throwable t) {
            return null;
        }
    }

    private static JsonObject runOnClientThread(Supplier<JsonObject> supplier) {
        Minecraft mc = getClientSafe();
        if (mc == null) {
            return JsonUtil.err("NO_CLIENT", "Minecraft client not available");
        }
        if (mc.isSameThread()) {
            try {
                return supplier.get();
            } catch (Throwable t) {
                return JsonUtil.err("CLIENT_ERROR", String.valueOf(t.getMessage()));
            }
        }
        CompletableFuture<JsonObject> future = new CompletableFuture<>();
        mc.execute(() -> {
            try {
                future.complete(supplier.get());
            } catch (Throwable t) {
                future.complete(JsonUtil.err("CLIENT_ERROR", String.valueOf(t.getMessage())));
            }
        });
        try {
            return future.get(MAIN_THREAD_TIMEOUT_MS, TimeUnit.MILLISECONDS);
        } catch (Exception e) {
            return JsonUtil.err("TIMEOUT", "Timed out waiting for client thread: " + e.getMessage());
        }
    }

    private static Field resolveMoveVectorField() {
        try {
            Field f = ClientInput.class.getDeclaredField("moveVector");
            f.setAccessible(true);
            return f;
        } catch (Throwable ignored) {
            try {
                for (Field f : ClientInput.class.getDeclaredFields()) {
                    if (f.getType() == Vec2.class) {
                        f.setAccessible(true);
                        return f;
                    }
                }
            } catch (Throwable t) {
                LOG.warn("[oalgomind] Could not resolve ClientInput.moveVector field: {}", t.toString());
            }
            return null;
        }
    }

    private static Method resolveMinecraftMethod(String name, Class<?>... params) {
        try {
            Method m = Minecraft.class.getDeclaredMethod(name, params);
            m.setAccessible(true);
            return m;
        } catch (Throwable t) {
            LOG.debug("[oalgomind] Could not resolve Minecraft.{}(): {}", name, t.toString());
            return null;
        }
    }
}
