package com.oalgocraft.core.perf;

import com.mojang.brigadier.builder.LiteralArgumentBuilder;
import com.oalgocraft.core.OalgoCraft;
import net.minecraft.ChatFormatting;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.core.BlockPos;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.permissions.PermissionCheck;
import net.minecraft.server.permissions.PermissionProviderCheck;
import net.minecraft.server.permissions.Permissions;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.ExperienceOrb;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.entity.projectile.arrow.AbstractArrow;
import net.minecraft.world.entity.projectile.arrow.ThrownTrident;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.block.state.BlockState;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.event.server.ServerStartingEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.event.tick.ServerTickEvent;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * Periodic server-side entity auto-cleaner running every 120 seconds (2,400 ticks).
 * <p>
 * Safely clears ground clutter (aged vanilla {@link ItemEntity} drops, TaCZ ballistic breaching
 * shell casings &amp; old dropped magazines, stuck arrows, and stale {@link ExperienceOrb}s)
 * while strictly protecting players, mobs, vehicles, contraptions, decorations, modded ItemEntity
 * subclasses, items in water/lava/fire or with pickup delay / no-gravity, items on/adjacent to
 * processing/storage/ritual blocks, enchanted or container-bearing stacks, custom-named items,
 * backpacks, shulker boxes, storage cells/disks, TaCZ guns, Ars Nouveau spell books, Tinkers'
 * Construct gear, and progression items.
 */
@EventBusSubscriber(modid = OalgoCraft.MOD_ID)
public final class ServerEntityAutoCleaner {
    public static final int INTERVAL_TICKS = 120 * 20;      // 120 seconds
    public static final int WARN_10S_TICK = INTERVAL_TICKS - (10 * 20);
    public static final int MIN_ITEM_AGE_TICKS = 60 * 20;   // 60s grace for normal dropped items
    public static final int MIN_MAGAZINE_AGE_TICKS = 30 * 20;
    public static final int MIN_ARROW_AGE_TICKS = 10 * 20;
    public static final int MIN_XP_AGE_TICKS = 60 * 20;

    static final String SHELL_CASING_ENTITY_ID = "tacz_tactical_breaching:shell_casing";
    static final String DROPPED_MAGAZINE_ENTITY_ID = "tacz_tactical_breaching:dropped_magazine";

    private static final Set<String> PROTECTED_ITEM_IDS = Set.of(
            "minecraft:nether_star",
            "minecraft:elytra",
            "minecraft:heavy_core",
            "minecraft:totem_of_undying",
            "tacz:modern_kinetic_gun"
    );

    private static final List<String> PROTECTED_ITEM_PATH_SUBSTRINGS = List.of(
            "cell",
            "disk",
            "drive",
            "backpack",
            "shulker",
            "satchel",
            "pouch",
            "bag",
            "crate",
            "mekasuit",
            "mekatool",
            "draconic",
            "chaotic",
            "wyvern",
            "infinity",
            "singularity",
            "relic",
            "artifact",
            "tombstone",
            "gravestone",
            "corpse",
            "spell_book",
            "modern_kinetic_gun"
    );

    private static final PermissionProviderCheck<CommandSourceStack> GAMEMASTER =
            Commands.hasPermission(new PermissionCheck.Require(Permissions.COMMANDS_GAMEMASTER));

    private static int tickCounter = 0;

    public record CleanResult(int items, int clutter, int xpOrbs) {
        public int total() {
            return items + clutter + xpOrbs;
        }
    }

    private ServerEntityAutoCleaner() {
    }

    @SubscribeEvent
    public static void onServerStarting(ServerStartingEvent event) {
        resetCounter();
    }

    @SubscribeEvent
    public static void onServerStopped(ServerStoppedEvent event) {
        resetCounter();
    }

    @SubscribeEvent
    public static void onServerTickPost(ServerTickEvent.Post event) {
        MinecraftServer server = event.getServer();
        if (server == null) {
            return;
        }
        tickCounter++;
        boolean playersOnline = !server.getPlayerList().getPlayers().isEmpty();

        if (tickCounter == WARN_10S_TICK) {
            if (playersOnline) {
                broadcast(server, Component.literal("[OalgoCraft] Pulizia entità a terra tra 10 secondi!")
                        .withStyle(ChatFormatting.YELLOW));
            }
            return;
        }
        if (tickCounter >= INTERVAL_TICKS) {
            tickCounter = 0;
            CleanResult result = cleanNow(server, false);
            if (result.total() > 0) {
                OalgoCraft.LOG.info(
                        "[oalgocraft] EntityAutoCleaner removed {} entities ({} items, {} casings/projectiles, {} xp orbs)",
                        result.total(), result.items(), result.clutter(), result.xpOrbs());
            }
        }
    }

    public static LiteralArgumentBuilder<CommandSourceStack> buildCommand() {
        return Commands.literal("clean")
                .requires(GAMEMASTER)
                .executes(ctx -> {
                    CleanResult res = cleanNow(ctx.getSource().getServer(), true);
                    tickCounter = 0;
                    ctx.getSource().sendSuccess(() -> Component.literal(String.format(
                            Locale.ROOT,
                            "[OalgoCraft] Pulizia manuale completata: rimosse %d entità (%d oggetti, %d bossoli/proiettili, %d sfere XP).",
                            res.total(), res.items(), res.clutter(), res.xpOrbs())), true);
                    return res.total();
                })
                .then(Commands.literal("status")
                        .executes(ctx -> {
                            int remainingSec = getSecondsUntilNextClean();
                            ctx.getSource().sendSuccess(() -> Component.literal(String.format(
                                    Locale.ROOT,
                                    "[OalgoCraft] Auto-clean entità attivo ogni %ds (prossima pulizia tra %ds).",
                                    INTERVAL_TICKS / 20, remainingSec)), false);
                            return remainingSec;
                        }));
    }

    public static CleanResult cleanNow(MinecraftServer server, boolean forceManual) {
        if (server == null) {
            return new CleanResult(0, 0, 0);
        }
        int removedItems = 0;
        int removedClutter = 0;
        int removedXp = 0;

        for (ServerLevel level : server.getAllLevels()) {
            List<Entity> toDiscard = new ArrayList<>();
            for (Entity entity : level.getAllEntities()) {
                if (entity == null || entity.isRemoved()) {
                    continue;
                }
                if (entity instanceof ItemEntity itemEntity) {
                    int minAge = forceManual ? 0 : MIN_ITEM_AGE_TICKS;
                    if (itemEntity.getAge() >= minAge
                            && !isProtectedItemEntity(itemEntity)
                            && !isOnProtectedBlock(level, itemEntity)) {
                        toDiscard.add(entity);
                        removedItems++;
                    }
                    continue;
                }
                if (entity instanceof ExperienceOrb) {
                    if (forceManual || entity.tickCount >= MIN_XP_AGE_TICKS) {
                        toDiscard.add(entity);
                        removedXp++;
                    }
                    continue;
                }
                if (entity instanceof AbstractArrow && !(entity instanceof ThrownTrident)) {
                    if (entity.onGround() && (forceManual || entity.tickCount >= MIN_ARROW_AGE_TICKS)) {
                        toDiscard.add(entity);
                        removedClutter++;
                    }
                    continue;
                }
                Identifier typeId = BuiltInRegistries.ENTITY_TYPE.getKey(entity.getType());
                if (typeId != null && shouldCleanCustomClutter(typeId.toString(), entity.tickCount, forceManual)) {
                    toDiscard.add(entity);
                    removedClutter++;
                }
            }
            for (Entity entity : toDiscard) {
                if (!entity.isRemoved()) {
                    entity.discard();
                }
            }
        }
        return new CleanResult(removedItems, removedClutter, removedXp);
    }

    static boolean shouldCleanCustomClutter(String entityTypeId, int tickCount, boolean forceManual) {
        if (entityTypeId == null) {
            return false;
        }
        if (SHELL_CASING_ENTITY_ID.equals(entityTypeId)) {
            return true;
        }
        if (DROPPED_MAGAZINE_ENTITY_ID.equals(entityTypeId)) {
            return forceManual || tickCount >= MIN_MAGAZINE_AGE_TICKS;
        }
        return false;
    }

    static boolean isProtectedItemEntity(ItemEntity itemEntity) {
        if (itemEntity == null) {
            return true;
        }
        if (hasProtectedEntityState(
                itemEntity.getClass() == ItemEntity.class,
                itemEntity.hasCustomName(),
                itemEntity.isInvulnerable(),
                itemEntity.hasPickUpDelay(),
                itemEntity.isNoGravity(),
                itemEntity.isInWater(),
                itemEntity.isInLava(),
                itemEntity.isOnFire())) {
            return true;
        }
        Set<String> tags = itemEntity.entityTags();
        if (tags.contains("oalgo_keep") || tags.contains("no_clear")) {
            return true;
        }
        return isProtectedItemStack(itemEntity.getItem());
    }

    static boolean hasProtectedEntityState(
            boolean exactVanillaItemEntityClass,
            boolean customName,
            boolean invulnerable,
            boolean pickUpDelay,
            boolean noGravity,
            boolean inWater,
            boolean inLava,
            boolean onFire) {
        return !exactVanillaItemEntityClass
                || customName
                || invulnerable
                || pickUpDelay
                || noGravity
                || inWater
                || inLava
                || onFire;
    }

    static boolean isProtectedItemStack(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        if (hasProtectedItemComponents(
                stack.has(DataComponents.CUSTOM_NAME),
                stack.isEnchanted(),
                stack.has(DataComponents.STORED_ENCHANTMENTS),
                stack.has(DataComponents.CONTAINER),
                stack.has(DataComponents.BUNDLE_CONTENTS))) {
            return true;
        }
        Identifier itemId = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return isProtectedItemId(itemId != null ? itemId.toString() : null);
    }

    static boolean hasProtectedItemComponents(
            boolean customName,
            boolean enchanted,
            boolean storedEnchantments,
            boolean container,
            boolean bundleContents) {
        return customName
                || enchanted
                || storedEnchantments
                || container
                || bundleContents;
    }

    static boolean isProtectedItemId(String itemId) {
        if (itemId == null || itemId.isEmpty()) {
            return false;
        }
        String lower = itemId.toLowerCase(Locale.ROOT);
        if (PROTECTED_ITEM_IDS.contains(lower)) {
            return true;
        }
        int colon = lower.indexOf(':');
        if (colon <= 0 || colon >= lower.length() - 1) {
            return false;
        }
        String ns = lower.substring(0, colon);
        String path = lower.substring(colon + 1);
        if ("oalgocraft".equals(ns) || "tconstruct".equals(ns)) {
            return true;
        }
        for (String sub : PROTECTED_ITEM_PATH_SUBSTRINGS) {
            if (path.contains(sub)) {
                return true;
            }
        }
        return false;
    }

    static boolean isOnProtectedBlock(ServerLevel level, ItemEntity itemEntity) {
        if (level == null || itemEntity == null) {
            return false;
        }
        BlockPos pos = itemEntity.blockPosition();
        BlockPos[] positionsToCheck = new BlockPos[] {
                pos,
                pos.below(),
                pos.north(),
                pos.south(),
                pos.east(),
                pos.west()
        };
        for (BlockPos checkPos : positionsToCheck) {
            if (level.isLoaded(checkPos) && isProtectedSupportBlockId(blockIdAt(level, checkPos))) {
                return true;
            }
        }
        return false;
    }

    private static String blockIdAt(ServerLevel level, BlockPos pos) {
        BlockState state = level.getBlockState(pos);
        Identifier id = BuiltInRegistries.BLOCK.getKey(state.getBlock());
        return id != null ? id.toString() : null;
    }

    static boolean isProtectedSupportBlockId(String blockId) {
        if (blockId == null || blockId.isEmpty()) {
            return false;
        }
        String lower = blockId.toLowerCase(Locale.ROOT);
        int colon = lower.indexOf(':');
        if (colon <= 0 || colon >= lower.length() - 1) {
            return false;
        }
        String ns = lower.substring(0, colon);
        String path = lower.substring(colon + 1);

        if ("minecraft".equals(ns)) {
            return "hopper".equals(path)
                    || "fire".equals(path)
                    || "soul_fire".equals(path)
                    || "campfire".equals(path)
                    || "soul_campfire".equals(path);
        }
        if ("immersiveengineering".equals(ns) && path.contains("conveyor")) {
            return true;
        }
        if ("industrialforegoing".equals(ns) && path.contains("conveyor")) {
            return true;
        }
        if ("create".equals(ns)
                || ns.startsWith("create_")
                || "createcasing".equals(ns)
                || "createdieselgenerators".equals(ns)
                || "trading_floor".equals(ns)
                || "direct_chute".equals(ns)) {
            return "belt".equals(path)
                    || path.endsWith("_belt")
                    || path.contains("conveyor")
                    || "depot".equals(path)
                    || path.endsWith("_depot")
                    || "chute".equals(path)
                    || path.endsWith("_chute")
                    || "basin".equals(path)
                    || path.endsWith("_basin")
                    || path.contains("funnel")
                    || "weighted_ejector".equals(path)
                    || path.contains("crushing_wheel")
                    || "millstone".equals(path)
                    || "encased_fan".equals(path)
                    || path.endsWith("_encased_fan")
                    || "nozzle".equals(path)
                    || "drain".equals(path)
                    || path.endsWith("_drain")
                    || "spout".equals(path)
                    || path.endsWith("_spout");
        }
        if ("occultism".equals(ns)) {
            return "spirit_fire".equals(path)
                    || "sacrificial_bowl".equals(path)
                    || "golden_sacrificial_bowl".equals(path)
                    || path.endsWith("_sacrificial_bowl");
        }
        if ("ars_nouveau".equals(ns)) {
            return "arcane_pedestal".equals(path)
                    || "imbuement_chamber".equals(path)
                    || "enchanting_apparatus".equals(path);
        }
        if ("malum".equals(ns)) {
            return "spirit_altar".equals(path)
                    || "item_pedestal".equals(path)
                    || path.endsWith("_item_pedestal")
                    || "item_stand".equals(path)
                    || path.endsWith("_item_stand");
        }
        if ("forbidden_arcanus".equals(ns)) {
            return "hephaestus_forge".equals(path)
                    || path.startsWith("hephaestus_forge")
                    || "darkstone_pedestal".equals(path);
        }
        return false;
    }

    static boolean isVerticalConveyorBlockId(String blockId) {
        if (blockId == null || blockId.isEmpty()) {
            return false;
        }
        String lower = blockId.toLowerCase(Locale.ROOT);
        return lower.startsWith("immersiveengineering:") && lower.contains("conveyor_vertical");
    }

    static void resetCounter() {
        tickCounter = 0;
    }

    static int getTickCounter() {
        return tickCounter;
    }

    public static int getSecondsUntilNextClean() {
        int remainingTicks = Math.max(0, INTERVAL_TICKS - tickCounter);
        return (remainingTicks + 19) / 20;
    }

    private static void broadcast(MinecraftServer server, Component msg) {
        server.getPlayerList().broadcastSystemMessage(msg, false);
    }
}
