package com.oalgocraft.core.events;

import com.oalgocraft.core.compat.NourishedReadmeBridge;

import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.compat.StaleServerReferences;
import com.oalgocraft.core.network.AgeStatePayload;
import com.oalgocraft.core.network.RulesSyncPayload;
import com.oalgocraft.core.progression.AgeState;
import com.oalgocraft.core.progression.QuestAgeProgression;
import com.oalgocraft.core.progression.StarterBookGrants;
import com.oalgocraft.core.rules.AgeLock;
import com.oalgocraft.core.rules.AgeRules;
import com.oalgocraft.core.rules.RulesManager;
import com.mojang.brigadier.exceptions.CommandSyntaxException;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.ResourceKey;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.AnvilMenu;
import net.minecraft.world.inventory.BeaconMenu;
import net.minecraft.world.inventory.BrewingStandMenu;
import net.minecraft.world.inventory.EnchantmentMenu;
import net.minecraft.world.inventory.SmithingMenu;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.AnvilBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.scores.Objective;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.capabilities.EntityCapability;
import net.neoforged.neoforge.common.util.FakePlayer;
import net.minecraft.server.permissions.PermissionSet;
import net.minecraft.util.Prediction;
import net.minecraft.util.TriState;
import net.neoforged.neoforge.event.level.block.BreakBlockEvent;
import net.neoforged.neoforge.event.RegisterCommandsEvent;
import net.neoforged.neoforge.event.entity.EntityTravelToDimensionEvent;
import net.neoforged.neoforge.event.entity.living.LivingDeathEvent;
import net.neoforged.neoforge.event.entity.living.LivingEquipmentChangeEvent;
import net.neoforged.neoforge.event.entity.player.AttackEntityEvent;
import net.neoforged.neoforge.event.entity.player.PlayerContainerEvent;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.entity.player.PlayerInteractEvent;
import net.neoforged.neoforge.event.level.BlockEvent;
import net.neoforged.neoforge.event.server.ServerStartingEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.event.tick.PlayerTickEvent;
import net.neoforged.neoforge.network.PacketDistributor;

import java.io.IOException;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import java.util.function.BooleanSupplier;
import java.util.function.Predicate;

@EventBusSubscriber(modid = OalgoCraft.MOD_ID)
public final class CoreEvents {
    static final Component LOCKED_NOTICE =
            Component.translatableWithFallback(AgeLock.SEALED_NOTICE_KEY, AgeLock.SEALED_NOTICE_FALLBACK);
    static final long LOCK_NOTICE_COOLDOWN_NS = TimeUnit.MILLISECONDS.toNanos(2_000L);

    private static final ConcurrentHashMap<UUID, Long> LAST_LOCK_NOTICE_NS = new ConcurrentHashMap<>();

    private static final ResourceKey<Level> AGE16_DIMENSION =
            ResourceKey.create(net.minecraft.core.registries.Registries.DIMENSION, Identifier.fromNamespaceAndPath("oalgocraft", "age16"));
    private static final Identifier SINGULARITY_CORE_ID =
            Identifier.fromNamespaceAndPath("oalgocraft", "singularity_core");
    private static final Identifier ENDER_GUARDIAN_ID =
            Identifier.fromNamespaceAndPath("cataclysm", "ender_guardian");

    private static final Map<Integer, ResourceKey<Level>> ATTUNEMENT_DIMENSIONS = Map.of(
            7, ResourceKey.create(net.minecraft.core.registries.Registries.DIMENSION, Identifier.fromNamespaceAndPath("oalgocraft", "age07")),
            9, ResourceKey.create(net.minecraft.core.registries.Registries.DIMENSION, Identifier.fromNamespaceAndPath("oalgocraft", "age09")),
            13, ResourceKey.create(net.minecraft.core.registries.Registries.DIMENSION, Identifier.fromNamespaceAndPath("oalgocraft", "age13")),
            14, ResourceKey.create(net.minecraft.core.registries.Registries.DIMENSION, Identifier.fromNamespaceAndPath("oalgocraft", "age14")),
            15, ResourceKey.create(net.minecraft.core.registries.Registries.DIMENSION, Identifier.fromNamespaceAndPath("oalgocraft", "age15")),
            16, AGE16_DIMENSION
    );

    private CoreEvents() {
    }

    @SubscribeEvent
    public static void onServerStarting(ServerStartingEvent event) {
        NourishedReadmeBridge.materializeBundledReadmes();
        clearAllLockNoticeState();
        AgeState.clearCache();
        AgeState.ensureObjective(event.getServer());
        QuestAgeProgression.loadUnlockMap();
        try {
            RulesManager.loadServer();
            RulesManager.logFallbackSummary();
            com.oalgocraft.core.loot.LootBalanceConfig.loadServer();
        } catch (IOException | IllegalArgumentException e) {
            throw new IllegalStateException("OalgoCraft cannot start without a valid config/oalgocraft/ages.json", e);
        }
    }

    @SubscribeEvent
    public static void onDatapackSync(net.neoforged.neoforge.event.OnDatapackSyncEvent event) {
        if (event.getPlayer() != null) {
            return;
        }
        try {
            com.oalgocraft.core.loot.LootBalanceConfig.loadServer();
        } catch (RuntimeException e) {
            org.slf4j.LoggerFactory.getLogger(CoreEvents.class)
                    .warn("Failed to reload config/oalgocraft/loot_balance.json on /reload: {}", e.getMessage());
        }
    }

    @SubscribeEvent
    public static void onServerStopped(ServerStoppedEvent event) {
        clearAllLockNoticeState();
        AgeState.clearCache();
        StaleServerReferences.release(event.getServer());
    }

    @SubscribeEvent
    public static void onLogout(PlayerEvent.PlayerLoggedOutEvent event) {
        UUID uuid = event.getEntity().getUUID();
        clearLockNoticeState(uuid);
        if (event.getEntity() instanceof ServerPlayer player) AgeState.restoreLostScore(player);
        AgeState.invalidate(uuid);
    }

    /** Autosaves write the player before the scoreboard, so a crash after a death does not cost the Age. */
    @SubscribeEvent
    public static void onPlayerSave(PlayerEvent.SaveToFile event) {
        if (event.getEntity() instanceof ServerPlayer player) AgeState.restoreLostScore(player);
    }

    @SubscribeEvent
    public static void onLogin(PlayerEvent.PlayerLoggedInEvent event) {
        if (!(event.getEntity() instanceof ServerPlayer player)) return;
        int savedAge = AgeState.getAge(player); // New players receive Age 1.
        int questAge = QuestAgeProgression.highestCompletedAge(player);
        if (questAge >= AgeState.MAX_AGE) player.getPersistentData().putBoolean("oalgocraft_boss_unlocked", true);
        PacketDistributor.sendToPlayer(player, new RulesSyncPayload(RulesManager.server().rules().rawJson()));
        if (questAge > savedAge) {
            AgeState.setAge(player, questAge, true);
        } else {
            AgeState.sync(player);
            if (savedAge > AgeState.MIN_AGE) {
                StarterBookGrants.grantUnlockedBooks(player, savedAge);
            }
        }
    }

    /** NeoForge copies only the PlayerPersisted sub-tag to the new player entity, so carry the boss flag over death. */
    @SubscribeEvent
    public static void onClone(PlayerEvent.Clone event) {
        if (event.getOriginal().getPersistentData().getBooleanOr("oalgocraft_boss_unlocked", false)) {
            event.getEntity().getPersistentData().putBoolean("oalgocraft_boss_unlocked", true);
        }
        StarterBookGrants.copyOnClone(event.getOriginal(), event.getEntity());
    }

    @SubscribeEvent
    public static void onRespawn(PlayerEvent.PlayerRespawnEvent event) {
        if (event.getEntity() instanceof ServerPlayer player) AgeState.sync(player);
    }

    @SubscribeEvent
    public static void onPlayerTick(PlayerTickEvent.Post event) {
        if (!(event.getEntity() instanceof ServerPlayer player) || player instanceof FakePlayer) return;
        // Picking up, carrying, and storing locked items in regular inventory/hotbar/offhand/chests/barrels/backpacks
        // is allowed; this scan only unequips locked wearables from Armor/Curios/Accessories slots back to regular
        // inventory (dropping only if full). Players are staggered by entity id so they are not all scanned on the same tick.
        if (((player.tickCount + player.getId()) & 3) != 0) return;
        ejectLockedInventory(player);
    }

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void onRightClickItem(PlayerInteractEvent.RightClickItem event) {
        if (!(event.getEntity() instanceof ServerPlayer player)) return;
        ItemStack held = player.getItemInHand(event.getHand());
        if (isOalgoItem(held, "singularity_catalyst")) {
            summonFinalBoss(player, held, event);
            return;
        }
        if (isAttunement(held)) {
            useAttunement(player, held, event);
            return;
        }
        if (AgeLock.isLocked(player, held)) cancelInteraction(event, player);
    }

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void onEntityInteract(PlayerInteractEvent.EntityInteract event) {
        if (!(event.getEntity() instanceof ServerPlayer player)) return;
        if (AgeLock.isLocked(player, player.getItemInHand(event.getHand()))) {
            cancelInteraction(event, player);
        }
    }

    public enum RightClickBlockAction {
        ALLOW,
        DENY_ITEM_USE_ONLY,
        CANCEL
    }

    /**
     * Returns whether right-clicking {@code state} interacts with a machine, container, anvil, or
     * stateless workstation (anything with a block entity, anvil tag/class, or menu provider).
     * Decorative blocks return {@code false} so unlocked blocks/torches can still be placed against them.
     */
    static boolean isInteractiveStation(BlockState state, Level level, BlockPos pos) {
        return state.hasBlockEntity()
                || isAnvilBlock(state)
                || state.getMenuProvider(level, pos) != null;
    }

    static boolean isAnvilBlock(BlockState state) {
        return state != null && (state.is(BlockTags.ANVIL) || state.getBlock() instanceof AnvilBlock);
    }

    /**
     * Pure helper ensuring chipped, damaged, and modded anvil variants inherit any Age lock placed
     * on canonical {@code minecraft:anvil} as well as their own item ID.
     */
    static boolean isLockedBlockOrAnvilVariant(
            boolean isAnvil,
            BooleanSupplier isBlockItemLocked,
            BooleanSupplier isCanonicalAnvilLocked) {
        return isBlockItemLocked.getAsBoolean() || (isAnvil && isCanonicalAnvilLocked.getAsBoolean());
    }

    /**
     * Pure decision helper for {@link #onRightClickBlock(PlayerInteractEvent.RightClickBlock)}:
     * checks the clicked interactive station first, then allows opening an unlocked container or
     * station while holding a sealed item (unless sneaking) by denying only held-item use.
     */
    public static RightClickBlockAction resolveRightClickBlock(
            boolean isInteractiveStation,
            BooleanSupplier isBlockItemLocked,
            BooleanSupplier isHeldItemLocked,
            boolean isShiftKeyDown) {
        if (isInteractiveStation && isBlockItemLocked.getAsBoolean()) {
            return RightClickBlockAction.CANCEL;
        }
        if (!isHeldItemLocked.getAsBoolean()) {
            return RightClickBlockAction.ALLOW;
        }
        return (!isShiftKeyDown && isInteractiveStation)
                ? RightClickBlockAction.DENY_ITEM_USE_ONLY
                : RightClickBlockAction.CANCEL;
    }

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void onRightClickBlock(PlayerInteractEvent.RightClickBlock event) {
        if (!(event.getEntity() instanceof ServerPlayer player)) return;
        com.oalgocraft.core.rules.ItemAges ages = RulesManager.server();
        AgeRules rules = ages.rules();
        if (player.isCreative() && rules.exemptCreative()) return;
        int playerAge = AgeState.getAge(player);
        if (playerAge >= rules.maxAge()) return;
        // Machines / anvils / workstations from a later Age (e.g. found in structures or placed by a more advanced teammate) cannot be used.
        BlockState state = player.level().getBlockState(event.getPos());
        boolean interactiveStation = isInteractiveStation(state, player.level(), event.getPos());
        boolean anvil = isAnvilBlock(state);
        RightClickBlockAction action = resolveRightClickBlock(
                interactiveStation,
                () -> isLockedBlockOrAnvilVariant(
                        anvil,
                        () -> {
                            Item blockItem = state.getBlock().asItem();
                            return blockItem != Items.AIR && ages.age(blockItem) > playerAge;
                        },
                        () -> ages.age(Items.ANVIL) > playerAge
                ),
                () -> ages.age(player.getItemInHand(event.getHand())) > playerAge,
                player.isShiftKeyDown()
        );
        switch (action) {
            case DENY_ITEM_USE_ONLY -> event.setUseItem(TriState.FALSE);
            case CANCEL -> cancelInteraction(event, player);
            case ALLOW -> {
            }
        }
    }

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void onBlockPlace(BlockEvent.EntityPlaceEvent event) {
        if (!(event.getEntity() instanceof ServerPlayer player)) return;
        com.oalgocraft.core.rules.ItemAges ages = RulesManager.server();
        AgeRules rules = ages.rules();
        if (player.isCreative() && rules.exemptCreative()) return;
        int playerAge = AgeState.getAge(player);
        if (playerAge >= rules.maxAge()) return;
        BlockState placedState = event.getPlacedBlock();
        boolean anvil = isAnvilBlock(placedState);
        if (isLockedBlockOrAnvilVariant(
                anvil,
                () -> {
                    Item placed = placedState.getBlock().asItem();
                    return placed != Items.AIR && ages.age(placed) > playerAge;
                },
                () -> ages.age(Items.ANVIL) > playerAge)) {
            event.setCanceled(true);
            notifyLocked(player);
        }
    }

    static Item workstationItemForMenu(AbstractContainerMenu menu) {
        if (menu instanceof AnvilMenu) return Items.ANVIL;
        if (menu instanceof BeaconMenu) return Items.BEACON;
        if (menu instanceof EnchantmentMenu) return Items.ENCHANTING_TABLE;
        if (menu instanceof SmithingMenu) return Items.SMITHING_TABLE;
        if (menu instanceof BrewingStandMenu) return Items.BREWING_STAND;
        return null;
    }

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void onContainerOpen(PlayerContainerEvent.Open event) {
        if (!(event.getEntity() instanceof ServerPlayer player)) return;
        Item workstationItem = workstationItemForMenu(event.getContainer());
        if (workstationItem != null && AgeLock.isLocked(player, workstationItem)) {
            player.closeContainer();
            notifyLocked(player);
        }
    }

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void onEquipmentChange(LivingEquipmentChangeEvent event) {
        if (!(event.getEntity() instanceof ServerPlayer player) || player instanceof FakePlayer) return;
        EquipmentSlot slot = event.getSlot();
        if (slot == null || !slot.isArmor()) return;
        ItemStack equipped = event.getTo();
        if (equipped == null || equipped.isEmpty() || !AgeLock.isLocked(player, equipped)) return;
        ItemStack preserved = equipped.copy();
        player.setItemSlot(slot, ItemStack.EMPTY);
        returnToInventoryOrDrop(player, preserved);
        notifyLocked(player);
    }

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void onLeftClickBlock(PlayerInteractEvent.LeftClickBlock event) {
        if (event.getEntity() instanceof ServerPlayer player && AgeLock.isLocked(player, player.getMainHandItem())) {
            event.setUseItem(TriState.FALSE);
            event.setCanceled(true);
            notifyLocked(player);
        }
    }

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void onAttack(AttackEntityEvent event) {
        if (event.getEntity() instanceof ServerPlayer player && AgeLock.isLocked(player, player.getMainHandItem())) {
            event.setCanceled(true);
            notifyLocked(player);
        }
    }

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void onBreak(BreakBlockEvent event) {
        if (event.getPlayer() instanceof ServerPlayer player && AgeLock.isLocked(player, player.getMainHandItem())) {
            event.setCanceled(true);
            notifyLocked(player);
        }
    }

    @SubscribeEvent
    public static void onCraft(PlayerEvent.ItemCraftedEvent event) {
        if (!(event.getEntity() instanceof ServerPlayer player)) return;
        ItemStack result = event.getCrafting();
        if (!AgeLock.isLocked(player, result)) return;
        ItemStack preserved = result.copy();
        result.setCount(0);
        dropPreserved(player, preserved);
        notifyLocked(player);
    }

    /**
     * Pure helper verifying whether a traveling entity or any indirect passenger is locked out of
     * the destination dimension (prevents vehicles/rockets such as CreatingSpace rockets from
     * teleporting away and dropping Age-locked riders mid-air).
     */
    static <T> boolean hasLockedDimensionTraveler(T root, Iterable<? extends T> passengers, Predicate<T> isLocked) {
        if (root != null && isLocked.test(root)) {
            return true;
        }
        if (passengers != null) {
            for (T passenger : passengers) {
                if (passenger != null && isLocked.test(passenger)) {
                    return true;
                }
            }
        }
        return false;
    }

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void onDimensionTravel(EntityTravelToDimensionEvent event) {
        Entity entity = event.getEntity();
        ResourceKey<Level> targetDimension = event.getDimension();
        boolean locked = hasLockedDimensionTraveler(
                entity,
                entity.getIndirectPassengers(),
                e -> e instanceof ServerPlayer player && isDimensionLocked(player, targetDimension)
        );
        if (locked) {
            event.setCanceled(true);
        }
    }

    /** {@return whether the Age of the player is too low for the dimension} Tells the player if it is. */
    public static boolean isDimensionLocked(ServerPlayer player, ResourceKey<Level> dimension) {
        AgeRules rules = RulesManager.server().rules();
        if (rules.dimensionAge(dimension.identifier().toString()) <= AgeState.getAge(player)) return false;
        notifyLocked(player);
        return true;
    }

    @SubscribeEvent
    public static void onFinalBossDeath(LivingDeathEvent event) {
        Entity entity = event.getEntity();
        if (entity.level().isClientSide() || !AGE16_DIMENSION.equals(entity.level().dimension())) return;
        if (!ENDER_GUARDIAN_ID.equals(BuiltInRegistries.ENTITY_TYPE.getKey(entity.getType()))) return;
        net.minecraft.world.item.Item coreItem = BuiltInRegistries.ITEM.getValue(SINGULARITY_CORE_ID);
        if (coreItem != null && coreItem != Items.AIR && entity.level() instanceof ServerLevel serverLevel) {
            ItemEntity core = entity.spawnAtLocation(serverLevel, new ItemStack(coreItem));
            if (core != null) core.setUnlimitedLifetime();
        }
    }

    /**
     * Items are never deleted: when a locked wearable cannot fit in regular inventory (or a locked craft slips past
     * container guards), it is dropped at the player's feet without despawning and skips the toss event so another mod
     * cancelling toss cannot lose the stack.
     */
    private static void dropPreserved(ServerPlayer player, ItemStack stack) {
        ItemEntity dropped = player.drop(stack, false, Prediction.SERVER_ONLY);
        if (dropped != null) {
            dropped.setUnlimitedLifetime();
        }
    }

    private static void returnToInventoryOrDrop(ServerPlayer player, ItemStack stack) {
        Inventory inventory = player.getInventory();
        com.oalgocraft.core.rules.ContainerAgeLock.returnToInventoryOrDrop(
                stack,
                inventory::add,
                overflow -> dropPreserved(player, overflow)
        );
    }

    /**
     * Runs every 4 ticks for every player (see onPlayerTick), so the player's Age and creative exemption are read once per call instead of
     * once per slot (each read is a scoreboard lookup), and players at the top Age skip the scan: every rule is
     * clamped to the highest Age when ages.json is parsed, so nothing can be locked for them.
     *
     * <p>Regular inventory/hotbar slots (0..35) and offhand storage (40) are intentionally left untouched so players can
     * keep and organize future-Age loot. Only equipped Armor slots (36..39) and Curios/Accessories slots are unequipped,
     * returning locked wearables to regular inventory first and dropping to the ground only when inventory is full.
     */
    /** Curios and Accessories keep their own slots outside the vanilla inventory; only touched when loaded. */
    private static final boolean CURIOS_LOADED = net.neoforged.fml.ModList.get().isLoaded("curios");
    private static final boolean ACCESSORIES_LOADED = net.neoforged.fml.ModList.get().isLoaded("accessories");

    private static void ejectLockedInventory(ServerPlayer player) {
        com.oalgocraft.core.rules.ItemAges ages = RulesManager.server();
        AgeRules rules = ages.rules();
        if (player.isCreative() && rules.exemptCreative()) return;
        int playerAge = AgeState.getAge(player);
        if (playerAge >= rules.maxAge()) return;
        Inventory inventory = player.getInventory();
        boolean found = false;
        int end = Math.min(com.oalgocraft.core.rules.ContainerAgeLock.LAST_ARMOR_SLOT, inventory.getContainerSize() - 1);
        for (int slot = com.oalgocraft.core.rules.ContainerAgeLock.FIRST_ARMOR_SLOT; slot <= end; slot++) {
            ItemStack stack = inventory.getItem(slot);
            if (stack == null || stack.isEmpty() || ages.age(stack) <= playerAge) {
                continue;
            }
            ItemStack preserved = stack.copy();
            inventory.setItem(slot, ItemStack.EMPTY);
            returnToInventoryOrDrop(player, preserved);
            found = true;
        }
        if (CURIOS_LOADED || ACCESSORIES_LOADED) {
            final int age = playerAge;
            Predicate<ItemStack> isLocked = stack -> ages.age(stack) > age;
            java.util.function.Consumer<ItemStack> returnOrDrop = stack -> returnToInventoryOrDrop(player, stack);
            if (CURIOS_LOADED) {
                found |= com.oalgocraft.core.compat.CuriosCompat.eject(player, isLocked, returnOrDrop);
            }
            if (ACCESSORIES_LOADED) {
                found |= com.oalgocraft.core.compat.AccessoriesCompat.eject(player, isLocked, returnOrDrop);
            }
        }
        if (found) notifyLocked(player);
    }

    private static void cancelInteraction(PlayerInteractEvent event, ServerPlayer player) {
        if (event instanceof PlayerInteractEvent.RightClickItem itemEvent) {
            itemEvent.setCanceled(true);
            itemEvent.setCancellationResult(InteractionResult.FAIL);
        } else if (event instanceof PlayerInteractEvent.RightClickBlock blockEvent) {
            blockEvent.setCanceled(true);
            blockEvent.setCancellationResult(InteractionResult.FAIL);
        } else if (event instanceof PlayerInteractEvent.EntityInteract entityEvent) {
            entityEvent.setCanceled(true);
            entityEvent.setCancellationResult(InteractionResult.FAIL);
        }
        notifyLocked(player);
    }

    public static void notifyLocked(ServerPlayer player) {
        if (player == null || player instanceof FakePlayer) {
            return;
        }
        if (shouldSendLockNotice(player.getUUID(), System.nanoTime())) {
            player.sendSystemMessage(LOCKED_NOTICE);
        }
    }

    static boolean shouldSendLockNotice(UUID playerId, long nowNanos) {
        if (playerId == null) {
            return false;
        }
        boolean[] allowed = new boolean[1];
        LAST_LOCK_NOTICE_NS.compute(playerId, (id, previous) -> {
            if (previous == null || nowNanos - previous >= LOCK_NOTICE_COOLDOWN_NS) {
                allowed[0] = true;
                return nowNanos;
            }
            return previous;
        });
        return allowed[0];
    }

    static void clearLockNoticeState(UUID playerId) {
        if (playerId == null) {
            return;
        }
        LAST_LOCK_NOTICE_NS.remove(playerId);
    }

    static void clearAllLockNoticeState() {
        LAST_LOCK_NOTICE_NS.clear();
    }

    private static boolean isOalgoItem(ItemStack stack, String path) {
        if (stack.isEmpty()) return false;
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return OalgoCraft.MOD_ID.equals(key.getNamespace()) && path.equals(key.getPath());
    }

    private static boolean isItem(ItemStack stack, String id) {
        return !stack.isEmpty() && BuiltInRegistries.ITEM.getKey(stack.getItem()).toString().equals(id);
    }

    private static boolean isAttunement(ItemStack stack) {
        if (stack.isEmpty()) return false;
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return OalgoCraft.MOD_ID.equals(key.getNamespace()) && key.getPath().startsWith("attunement_age");
    }

    private static void useAttunement(ServerPlayer player, ItemStack stack, PlayerInteractEvent.RightClickItem event) {
        String suffix = BuiltInRegistries.ITEM.getKey(stack.getItem()).getPath().substring("attunement_age".length());
        int age;
        try {
            age = Integer.parseInt(suffix);
        } catch (NumberFormatException ignored) {
            return;
        }
        ResourceKey<Level> key = ATTUNEMENT_DIMENSIONS.get(age);
        if (key == null) return;
        ResourceKey<Level> target = player.level().dimension().equals(key) ? Level.OVERWORLD : key;
        int required = target == Level.OVERWORLD ? 1 : RulesManager.server().rules().dimensionAge(target.identifier().toString());
        if (required > AgeState.getAge(player)) {
            cancelInteraction(event, player);
            return;
        }
        ServerLevel destination = player.level().getServer().getLevel(target);
        if (destination == null) {
            player.sendSystemMessage(Component.literal("That frontier is not available in this world."));
            event.setCanceled(true);
            return;
        }
        BlockPos landing = com.oalgocraft.core.progression.AttunementSpawnSafety.resolveAndPrepareLanding(destination, target);
        player.resetFallDistance();
        player.teleportTo(destination, landing.getX() + 0.5, landing.getY(), landing.getZ() + 0.5, Set.of(), player.getYRot(), player.getXRot(), false);
        player.sendSystemMessage(Component.literal(target == Level.OVERWORLD ? "Returned to the Overworld." : "Attunement carried you to " + target.identifier() + "."));
        event.setCanceled(true);
        event.setCancellationResult(InteractionResult.SUCCESS);
    }

    private static void summonFinalBoss(ServerPlayer player, ItemStack catalyst, PlayerInteractEvent.RightClickItem event) {
        event.setCanceled(true);
        event.setCancellationResult(InteractionResult.FAIL);
        if (!player.getPersistentData().getBooleanOr("oalgocraft_boss_unlocked", false)) {
            player.sendSystemMessage(Component.literal("Complete the Age of Singularity chapter before using this catalyst."));
            return;
        }
        if (AgeState.getAge(player) < 16 || !AGE16_DIMENSION.equals(player.level().dimension())) {
            player.sendSystemMessage(Component.literal("The catalyst only works in the Singularity arena."));
            return;
        }
        if (!hasAllRelics(player)) {
            player.sendSystemMessage(Component.literal("The catalyst needs all sixteen Age relics in your inventory."));
            return;
        }
        // Suppressed: the player should only see the guardian awakening, not the internal "Summoned new ..." feedback.
        java.util.concurrent.atomic.AtomicInteger result = new java.util.concurrent.atomic.AtomicInteger();
        CommandSourceStack source = player.createCommandSourceStack()
                .withPermission(net.minecraft.server.permissions.LevelBasedPermissionSet.OWNER)
                .withSuppressedOutput()
                .withCallback((success, val) -> { if (success) result.set(val > 0 ? val : 1); });
        player.level().getServer().getCommands().performPrefixedCommand(source,
                "summon cataclysm:ender_guardian ~ ~1 ~ {CustomName:\"The Singularity\",CustomNameVisible:1b,PersistenceRequired:1b,"
                        + "attributes:[{id:\"minecraft:max_health\",base:4000.0d},{id:\"minecraft:attack_damage\",base:60.0d},"
                        + "{id:\"minecraft:armor\",base:30.0d},{id:\"minecraft:armor_toughness\",base:20.0d},"
                        + "{id:\"minecraft:knockback_resistance\",base:1.0d}],Health:4000.0f}");
        if (result.get() <= 0) {
            player.sendSystemMessage(Component.literal("The final guardian could not be summoned here."));
            return;
        }
        removeAllRelics(player);
        catalyst.shrink(1);
        player.sendSystemMessage(Component.literal("The Singularity guardian has awakened."));
        event.setCancellationResult(InteractionResult.SUCCESS);
    }

    private static final java.util.Map<Identifier, Integer> RELIC_BITS = java.util.stream.IntStream.rangeClosed(1, 16)
            .boxed()
            .collect(java.util.stream.Collectors.toUnmodifiableMap(
                    age -> Identifier.fromNamespaceAndPath(
                            OalgoCraft.MOD_ID, "relic_" + com.oalgocraft.core.progression.AgeKeys.key(age)),
                    age -> 1 << (age - 1)));

    private static boolean hasAllRelics(ServerPlayer player) {
        int mask = 0;
        var inv = player.getInventory();
        for (int i = 0, n = inv.getContainerSize(); i < n; i++) {
            ItemStack stack = inv.getItem(i);
            if (stack.isEmpty()) continue;
            Integer bit = RELIC_BITS.get(BuiltInRegistries.ITEM.getKey(stack.getItem()));
            if (bit != null) {
                mask |= bit;
                if (mask == 0xFFFF) return true;
            }
        }
        return false;
    }

    private static void removeAllRelics(ServerPlayer player) {
        for (int age = 1; age <= 16; age++) {
            String id = "oalgocraft:relic_" + com.oalgocraft.core.progression.AgeKeys.key(age);
            for (int i = 0; i < player.getInventory().getContainerSize(); i++) {
                ItemStack stack = player.getInventory().getItem(i);
                if (isItem(stack, id)) {
                    stack.shrink(1);
                    break;
                }
            }
        }
    }

    private static int countItem(Inventory inventory, String id) {
        int count = 0;
        for (int i = 0; i < inventory.getContainerSize(); i++) {
            ItemStack stack = inventory.getItem(i);
            if (isItem(stack, id)) count += stack.getCount();
        }
        return count;
    }
}
