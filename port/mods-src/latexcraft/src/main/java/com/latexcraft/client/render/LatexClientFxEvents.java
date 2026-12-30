package com.latexcraft.client.render;

import com.latexcraft.ModConfig;
import com.latexcraft.ModDataComponents;
import com.latexcraft.compat.curios.CuriosCompat;
import com.latexcraft.item.armor.WearableHelper;
import com.latexcraft.item.armor.WearableLogic;
import java.util.HashMap;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Predicate;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.AbstractClientPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ParticleStatus;
import net.minecraft.util.RandomSource;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.sounds.BlockSoundSet;
import net.minecraft.world.level.block.state.BlockState;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.entity.EntityLeaveLevelEvent;
import net.neoforged.neoforge.event.level.LevelEvent;

/**
 * Client-only ambient visual FX event handler for LatexCraft on MC 26.4 / NeoForge 26.4.
 *
 * <p>Registered idempotently on {@link NeoForge#EVENT_BUS} via {@link #register()} (called strictly
 * on {@code Dist.CLIENT} from {@code LatexClientSetup}). Produces two bounded, low-cost effects:
 * <ol>
 *   <li><strong>Mirror-Wet Glossy Glint Sparkles:</strong> delicate specular sparkles drifting off
 *       moving players wearing {@code LATEX_GLOSS >= 0.98f} pieces.</li>
 *   <li><strong>Stiletto Heel Sparks:</strong> crisp sprint-stride and hard-landing metallic sparks
 *       when wearing {@code latex_heels} on stone or metal surfaces, respecting
 *       {@link ModConfig#enableLatexAmbientSounds()} and throttled per-player cadences.</li>
 * </ol>
 *
 * <p>Strictly optional-mod isolated: contains ZERO {@code dev.fbxskins.*}, {@code curios},
 * {@code industrialforegoing}, {@code titanium}, {@code jei}, or {@code iris} bytecode references.
 */
public final class LatexClientFxEvents {
    /** Minimum {@code LATEX_GLOSS} value activating Mirror-Wet glossy glint sparkles. */
    public static final float MIRROR_WET_GLOSS_THRESHOLD = 0.98f;

    /** Minimum ticks between Mirror-Wet glint sparkles per player (~2-3 glints/sec while moving). */
    public static final int MIRROR_GLINT_INTERVAL_TICKS = 7;

    /** Minimum ticks between sprinting stiletto heel sparks per player. */
    public static final int HEEL_SPRINT_SPARK_INTERVAL_TICKS = 6;

    /** Minimum ticks between hard-landing stiletto heel spark bursts per player. */
    public static final int HEEL_LANDING_SPARK_COOLDOWN_TICKS = 8;

    /** Minimum squared horizontal motion per tick (blocks^2/tick^2) considered "moving" for glints. */
    public static final double MIN_GLINT_SPEED_SQ = 0.0025;

    /** Minimum squared horizontal motion per tick triggering sprint heel sparks on remote/local players. */
    public static final double MIN_SPRINT_SPARK_SPEED_SQ = 0.045;

    /** Minimum ticks airborne + peak downward speed (blocks/tick) to trigger landing heel sparks. */
    public static final int MIN_LANDING_AIR_TICKS = 4;
    public static final double MIN_LANDING_DOWNWARD_SPEED = 0.28;

    /** Distance culling radius (squared) and hard cap on players processed per client tick. */
    private static final double MAX_FX_DISTANCE_SQ = 24.0 * 24.0;
    private static final int MAX_PLAYERS_PER_TICK = 8;
    private static final int MAX_TRACKED_STATES = 64;

    /** Lazy holder keeping Minecraft enum references out of {@code <clinit>} for pure-Java unit tests. */
    private static final class ClientSlots {
        static final EquipmentSlot[] VANILLA_WEARABLE_SLOTS = {
                EquipmentSlot.HEAD,
                EquipmentSlot.CHEST,
                EquipmentSlot.LEGS,
                EquipmentSlot.FEET,
                EquipmentSlot.OFFHAND
        };
    }

    /** Stone and metallic surface tokens that strike metallic stiletto tips to produce sparks. */
    private static final Set<String> SPARKABLE_SURFACE_TOKENS = Set.of(
            "stone", "metal", "anvil", "basalt", "deepslate", "deepslate_bricks",
            "deepslate_tiles", "polished_deepslate", "nether_bricks", "mud_bricks",
            "tuff", "tuff_bricks", "polished_tuff", "copper", "copper_bulb",
            "copper_grate", "calcite", "amethyst", "amethyst_cluster", "netherite_block",
            "ancient_debris", "lodestone", "chain", "lantern", "heavy_core", "vault",
            "trial_spawner", "dripstone_block", "pointed_dripstone", "gilded_blackstone",
            "nether_gold_ore", "nether_ore", "iron", "gold", "obsidian", "quartz",
            "terracotta", "concrete", "prismarine", "purpur", "sandstone", "blackstone",
            "end_stone", "cobblestone", "granite", "diorite", "andesite", "polished",
            "brick", "tile", "rubber_steel_block", "rubber_steel_grate",
            "hazard_rubber_block", "latex_tiles"
    );

    /** Non-sparking wood/glass/ice/soft tokens rejected explicitly before substring checks. */
    private static final Set<String> NON_SPARKABLE_TOKENS = Set.of(
            "wood", "bamboo_wood", "cherry_wood", "nether_wood", "bamboo", "glass",
            "ice", "packed_ice", "blue_ice", "coral_block", "bone_block"
    );

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    // Client-thread-only per-player FX tracking cache (allocated once per visible player).
    private static final Map<Integer, PlayerFxState> PLAYER_STATES = new HashMap<>(16);
    // Client-thread O(1) cache avoiding 22-substring scans on every sprint/landing check.
    private static final Map<Block, Boolean> SPARKABLE_BLOCK_CACHE = new IdentityHashMap<>(64);
    private static final Predicate<ItemStack> IS_MIRROR_WET_STACK = stack -> {
        if (stack.isEmpty()) {
            return false;
        }
        Float g = stack.get(ModDataComponents.LATEX_GLOSS.get());
        return g != null && isMirrorWetGloss(g);
    };

    private LatexClientFxEvents() {}

    /**
     * Idempotently registers client-side Mirror-Wet glint and stiletto heel spark listeners on
     * {@link NeoForge#EVENT_BUS}. Must only be invoked on {@code Dist.CLIENT}.
     */
    public static void register() {
        if (!REGISTERED.compareAndSet(false, true)) {
            return;
        }
        NeoForge.EVENT_BUS.addListener(LatexClientFxEvents::onClientTickPost);
        NeoForge.EVENT_BUS.addListener(LatexClientFxEvents::onEntityLeaveLevel);
        NeoForge.EVENT_BUS.addListener(LatexClientFxEvents::onLevelUnload);
        NeoForge.EVENT_BUS.addListener(LatexClientFxEvents::onClientLogout);
    }

    /** Returns {@code true} if {@link #register()} has already attached listeners. */
    public static boolean isRegistered() {
        return REGISTERED.get();
    }

    /** Clears all tracked client per-player FX states. */
    public static void clearState() {
        PLAYER_STATES.clear();
    }

    private static void onEntityLeaveLevel(EntityLeaveLevelEvent event) {
        if (event.getLevel().isClientSide()) {
            PLAYER_STATES.remove(event.getEntity().getId());
        }
    }

    private static void onLevelUnload(LevelEvent.Unload event) {
        if (event.getLevel().isClientSide()) {
            PLAYER_STATES.clear();
        }
    }

    private static void onClientLogout(ClientPlayerNetworkEvent.LoggingOut event) {
        PLAYER_STATES.clear();
    }

    private static void onClientTickPost(ClientTickEvent.Post event) {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.level == null || mc.player == null || mc.isPaused()) {
            return;
        }

        ParticleStatus particleStatus = mc.options.particles().get();
        if (particleStatus == ParticleStatus.MINIMAL) {
            return;
        }
        boolean ambientEnabled = ModConfig.enableLatexAmbientSounds();

        ClientLevel level = mc.level;
        AbstractClientPlayer localPlayer = mc.player;
        boolean localFirstPerson = mc.options.getCameraType().isFirstPerson();
        long gameTime = level.getGameTime();
        double refX = localPlayer.getX();
        double refY = localPlayer.getY();
        double refZ = localPlayer.getZ();

        List<AbstractClientPlayer> players = level.players();
        int processed = 0;

        for (int i = 0; i < players.size() && processed < MAX_PLAYERS_PER_TICK; i++) {
            AbstractClientPlayer player = players.get(i);
            if (!player.isAlive() || player.isSpectator() || player.isInvisible()) {
                continue;
            }
            double rx = player.getX() - refX;
            double ry = player.getY() - refY;
            double rz = player.getZ() - refZ;
            if ((rx * rx + ry * ry + rz * rz) > MAX_FX_DISTANCE_SQ) {
                continue;
            }

            processed++;
            tickPlayerFx(level, player, player == localPlayer && localFirstPerson, gameTime, false, ambientEnabled);
        }

        if (PLAYER_STATES.size() > MAX_TRACKED_STATES) {
            PLAYER_STATES.clear();
        }
    }

    private static void tickPlayerFx(
            ClientLevel level,
            AbstractClientPlayer player,
            boolean hideUpperFirstPerson,
            long gameTime,
            boolean particlesMinimal,
            boolean ambientEnabled
    ) {
        int entityId = player.getId();
        PlayerFxState state = PLAYER_STATES.get(entityId);
        double x = player.getX();
        double y = player.getY();
        double z = player.getZ();
        boolean onGround = player.onGround();

        if (state == null) {
            state = new PlayerFxState(x, y, z, onGround);
            PLAYER_STATES.put(entityId, state);
            return;
        }

        double dx = x - state.lastX;
        double dy = y - state.lastY;
        double dz = z - state.lastZ;
        double horizSpeedSq = dx * dx + dz * dz;
        boolean wasOnGround = state.wasOnGround;

        if (!onGround) {
            state.airTicks = Math.min(200, state.airTicks + 1);
            if (dy < 0.0 && (-dy) > state.peakDownwardSpeed) {
                state.peakDownwardSpeed = -dy;
            }
        }

        int capturedAirTicks = state.airTicks;
        double capturedFallSpeed = state.peakDownwardSpeed;

        state.lastX = x;
        state.lastY = y;
        state.lastZ = z;
        state.wasOnGround = onGround;
        if (onGround) {
            state.airTicks = 0;
            state.peakDownwardSpeed = 0.0;
        }

        // Ignore teleports / chunk warps (> 4 blocks/tick)
        if (horizSpeedSq > 16.0 || Math.abs(dy) > 4.0) {
            return;
        }

        // 1. Subtle bounded Mirror-Wet glossy glint sparkles (LATEX_GLOSS >= 0.98f while moving)
        long ticksSinceGlint = gameTime - state.lastGlintTick;
        if (!particlesMinimal
                && horizSpeedSq >= MIN_GLINT_SPEED_SQ
                && ticksSinceGlint >= MIRROR_GLINT_INTERVAL_TICKS) {
            if (tryResolveMirrorWetGear(player, state)
                    && shouldEmitMirrorGlint(state.scratchMaxGloss, horizSpeedSq, ticksSinceGlint, false)) {
                state.lastGlintTick = gameTime;
                emitMirrorWetGlintAroundPlayer(level, player, state.scratchTintArgb, hideUpperFirstPerson);
            }
        }

        // 2. Low-cost stiletto heel sparks on stone/metal surfaces (sprint + hard landing)
        if (ambientEnabled && !particlesMinimal) {
            long ticksSinceSpark = gameTime - state.lastHeelSparkTick;
            boolean wantLanding = !wasOnGround
                    && onGround
                    && capturedAirTicks >= MIN_LANDING_AIR_TICKS
                    && capturedFallSpeed >= MIN_LANDING_DOWNWARD_SPEED
                    && ticksSinceSpark >= HEEL_LANDING_SPARK_COOLDOWN_TICKS;
            boolean wantSprint = onGround
                    && !player.isShiftKeyDown()
                    && (player.isSprinting() || horizSpeedSq >= MIN_SPRINT_SPARK_SPEED_SQ)
                    && ticksSinceSpark >= HEEL_SPRINT_SPARK_INTERVAL_TICKS;

            if ((wantLanding || wantSprint) && WearableHelper.isWearingLatexHeels(player)) {
                BlockPos belowPos = player.getBlockPosBelowThatAffectsMyMovement();
                BlockState belowState = level.getBlockState(belowPos);
                boolean sparkSurface = isSparkableBlock(belowState);

                if (wantLanding && shouldEmitLandingHeelSpark(
                        true, wasOnGround, onGround, capturedAirTicks, capturedFallSpeed,
                        ticksSinceSpark, sparkSurface, true)) {
                    state.lastHeelSparkTick = gameTime;
                    LatexParticles.spawnHeelSpark(level, x, y + 0.03, z, dx, dz, true);
                } else if (wantSprint && shouldEmitSprintHeelSpark(
                        true, onGround, player.isShiftKeyDown(), player.isSprinting(),
                        horizSpeedSq, ticksSinceSpark, sparkSurface, true)) {
                    state.lastHeelSparkTick = gameTime;
                    state.heelFootToggle = !state.heelFootToggle;
                    double speed = Math.sqrt(horizSpeedSq);
                    double fwdX = speed > 1.0e-4 ? (dx / speed) : 0.0;
                    double fwdZ = speed > 1.0e-4 ? (dz / speed) : 0.0;
                    double sideSign = state.heelFootToggle ? 0.14 : -0.14;
                    double fx = x - fwdX * 0.14 + (-fwdZ) * sideSign;
                    double fz = z - fwdZ * 0.14 + fwdX * sideSign;
                    LatexParticles.spawnHeelSpark(level, fx, y + 0.02, fz, dx, dz, false);
                }
            }
        }
    }

    /**
     * Scans vanilla equipment slots (zero-alloc) and, only if Curios is loaded and no vanilla piece
     * matched, falls back to {@link WearableHelper#findEquippedWearables(net.minecraft.world.entity.LivingEntity)}
     * to detect any worn piece with {@code LATEX_GLOSS >= 0.98f}. Writes result into {@code state}.
     */
    private static boolean tryResolveMirrorWetGear(AbstractClientPlayer player, PlayerFxState state) {
        float bestGloss = -1.0f;
        int bestTint = ModDataComponents.DEFAULT_LATEX_COLOR;

        for (EquipmentSlot slot : ClientSlots.VANILLA_WEARABLE_SLOTS) {
            ItemStack stack = player.getItemBySlot(slot);
            if (stack.isEmpty()) {
                continue;
            }
            Float g = stack.get(ModDataComponents.LATEX_GLOSS.get());
            if (g != null && isMirrorWetGloss(g) && g > bestGloss) {
                bestGloss = g;
                bestTint = WearableHelper.getEquippedColor(stack);
            }
        }

        if (bestGloss < MIRROR_WET_GLOSS_THRESHOLD
                && CuriosCompat.isCuriosLoaded()
                && CuriosCompat.hasAnyCurio(player, IS_MIRROR_WET_STACK)) {
            List<ItemStack> equipped = WearableHelper.findEquippedWearables(player);
            for (int i = 0; i < equipped.size(); i++) {
                ItemStack stack = equipped.get(i);
                if (stack.isEmpty()) {
                    continue;
                }
                Float g = stack.get(ModDataComponents.LATEX_GLOSS.get());
                if (g != null && isMirrorWetGloss(g) && g > bestGloss) {
                    bestGloss = g;
                    bestTint = WearableHelper.getEquippedColor(stack);
                }
            }
        }

        state.scratchMaxGloss = bestGloss;
        state.scratchTintArgb = bestTint;
        return bestGloss >= MIRROR_WET_GLOSS_THRESHOLD;
    }

    private static void emitMirrorWetGlintAroundPlayer(
            ClientLevel level,
            AbstractClientPlayer player,
            int tintArgb,
            boolean hideUpperFirstPerson
    ) {
        RandomSource random = level.getRandom();
        double angle = random.nextDouble() * Math.PI * 2.0;
        double radius = Math.max(0.26, player.getBbWidth() * 0.56) + random.nextDouble() * 0.08;
        double minYFrac = 0.25;
        double maxYFrac = hideUpperFirstPerson ? 0.62 : 0.86;
        double py = player.getY() + player.getBbHeight() * (minYFrac + random.nextDouble() * (maxYFrac - minYFrac));
        double px = player.getX() + Math.cos(angle) * radius;
        double pz = player.getZ() + Math.sin(angle) * radius;
        LatexParticles.spawnMirrorWetGlint(level, px, py, pz, tintArgb);
    }

    /**
     * Runtime check deciding whether stepping/landing on {@code state} sparks stiletto heels.
     */
    @SuppressWarnings("deprecation")
    public static boolean isSparkableBlock(BlockState state) {
        if (state == null || state.isAir()) {
            return false;
        }
        Block block = state.getBlock();
        Boolean cached = SPARKABLE_BLOCK_CACHE.get(block);
        if (cached != null) {
            return cached;
        }
        Identifier blockId = BuiltInRegistries.BLOCK.getKey(block);
        String blockPath = blockId.getPath();
        boolean sparkable;
        if (WearableLogic.isSoftSurfaceToken(blockPath) || NON_SPARKABLE_TOKENS.contains(blockPath)) {
            sparkable = false;
        } else if (SPARKABLE_SURFACE_TOKENS.contains(blockPath)) {
            sparkable = true;
        } else {
            Optional<ResourceKey<BlockSoundSet>> sounds = state.getSounds();
            sparkable = sounds.isPresent()
                    ? isSparkableSurfaceId(sounds.get().identifier().getPath())
                    : isSparkableSurfaceId(blockPath);
        }
        SPARKABLE_BLOCK_CACHE.put(block, sparkable);
        return sparkable;
    }

    // -------------------------------------------------------------------------
    // Pure-Java gating helpers (unit-testable without booting Minecraft)
    // -------------------------------------------------------------------------

    /** Returns {@code true} iff {@code gloss} is finite and meets Mirror-Wet threshold ({@code >= 0.98f}). */
    public static boolean isMirrorWetGloss(float gloss) {
        return Float.isFinite(gloss) && gloss >= MIRROR_WET_GLOSS_THRESHOLD;
    }

    /** Evaluates whether a moving player should emit a throttled Mirror-Wet glossy glint sparkle. */
    public static boolean shouldEmitMirrorGlint(
            float maxGloss,
            double horizSpeedSq,
            long ticksSinceLastGlint,
            boolean particlesMinimal
    ) {
        if (particlesMinimal || !isMirrorWetGloss(maxGloss)) {
            return false;
        }
        if (!Double.isFinite(horizSpeedSq) || horizSpeedSq < MIN_GLINT_SPEED_SQ) {
            return false;
        }
        return ticksSinceLastGlint >= MIRROR_GLINT_INTERVAL_TICKS;
    }

    /**
     * Determines whether a block or {@link BlockSoundSet} identifier represents a hard stone or
     * metallic surface that triggers stiletto heel sparks (explicitly excluding soft &amp; wood blocks).
     */
    public static boolean isSparkableSurfaceId(String surfaceOrBlockId) {
        if (surfaceOrBlockId == null || surfaceOrBlockId.isBlank()) {
            return false;
        }
        String path = normalizeIdPath(surfaceOrBlockId);
        if (WearableLogic.isSoftSurfaceToken(path) || NON_SPARKABLE_TOKENS.contains(path)) {
            return false;
        }
        if (SPARKABLE_SURFACE_TOKENS.contains(path)) {
            return true;
        }
        if (path.contains("wool") || path.contains("grass") || path.contains("sand")
                || path.contains("snow") || path.contains("slime") || path.contains("honey")
                || (path.contains("mud") && !path.contains("brick"))
                || path.contains("moss") || path.contains("dirt") || path.contains("leaves")
                || path.contains("padded") || path.contains("goo") || path.contains("sponge")
                || path.contains("carpet") || path.contains("gravel")
                || path.contains("wood") || path.contains("plank") || path.contains("glass")
                || path.contains("ice")) {
            return false;
        }
        return path.contains("stone")
                || path.contains("metal")
                || path.contains("iron")
                || path.contains("steel")
                || path.contains("copper")
                || path.contains("gold")
                || path.contains("netherite")
                || path.contains("anvil")
                || path.contains("chain")
                || path.contains("grate")
                || path.contains("deepslate")
                || path.contains("basalt")
                || path.contains("tuff")
                || path.contains("brick")
                || path.contains("tile")
                || path.contains("quartz")
                || path.contains("terracotta")
                || path.contains("concrete")
                || path.contains("obsidian")
                || path.contains("amethyst")
                || path.contains("polished")
                || path.contains("dripstone");
    }

    /** Evaluates whether a sprinting player wearing {@code latex_heels} should emit stride sparks. */
    public static boolean shouldEmitSprintHeelSpark(
            boolean wearingHeels,
            boolean onGround,
            boolean sneaking,
            boolean sprinting,
            double horizSpeedSq,
            long ticksSinceLastSpark,
            boolean sparkableSurface,
            boolean ambientFxEnabled
    ) {
        if (!ambientFxEnabled || !wearingHeels || !onGround || sneaking || !sparkableSurface) {
            return false;
        }
        if (!Double.isFinite(horizSpeedSq) || (!sprinting && horizSpeedSq < MIN_SPRINT_SPARK_SPEED_SQ)) {
            return false;
        }
        if (sprinting && horizSpeedSq < MIN_GLINT_SPEED_SQ) {
            return false;
        }
        return ticksSinceLastSpark >= HEEL_SPRINT_SPARK_INTERVAL_TICKS;
    }

    /** Evaluates whether a player wearing {@code latex_heels} landing on stone/metal emits sparks. */
    public static boolean shouldEmitLandingHeelSpark(
            boolean wearingHeels,
            boolean wasOnGround,
            boolean onGround,
            int airTicks,
            double peakDownwardSpeed,
            long ticksSinceLastSpark,
            boolean sparkableSurface,
            boolean ambientFxEnabled
    ) {
        if (!ambientFxEnabled || !wearingHeels || wasOnGround || !onGround || !sparkableSurface) {
            return false;
        }
        if (airTicks < MIN_LANDING_AIR_TICKS) {
            return false;
        }
        if (!Double.isFinite(peakDownwardSpeed) || peakDownwardSpeed < MIN_LANDING_DOWNWARD_SPEED) {
            return false;
        }
        return ticksSinceLastSpark >= HEEL_LANDING_SPARK_COOLDOWN_TICKS;
    }

    private static String normalizeIdPath(String id) {
        String lower = id.trim().toLowerCase(Locale.ROOT);
        int colon = lower.indexOf(':');
        return colon >= 0 ? lower.substring(colon + 1) : lower;
    }

    private static final class PlayerFxState {
        double lastX;
        double lastY;
        double lastZ;
        boolean wasOnGround;
        int airTicks;
        double peakDownwardSpeed;
        long lastGlintTick = -1000L;
        long lastHeelSparkTick = -1000L;
        boolean heelFootToggle;
        float scratchMaxGloss = -1.0f;
        int scratchTintArgb = ModDataComponents.DEFAULT_LATEX_COLOR;

        PlayerFxState(double x, double y, double z, boolean onGround) {
            this.lastX = x;
            this.lastY = y;
            this.lastZ = z;
            this.wasOnGround = onGround;
        }
    }
}
