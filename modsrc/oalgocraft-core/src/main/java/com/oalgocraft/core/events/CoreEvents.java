package com.oalgocraft.core.events;

import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.network.AgeStatePayload;
import com.oalgocraft.core.network.RulesSyncPayload;
import com.oalgocraft.core.progression.AgeState;
import com.oalgocraft.core.progression.QuestAgeProgression;
import com.oalgocraft.core.rules.AgeLock;
import com.oalgocraft.core.rules.AgeRules;
import com.oalgocraft.core.rules.RulesManager;
import com.mojang.brigadier.exceptions.CommandSyntaxException;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.ResourceKey;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AnvilMenu;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.AnvilBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.scores.Objective;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.capabilities.EntityCapability;
import net.neoforged.neoforge.common.util.TriState;
import net.neoforged.neoforge.items.IItemHandler;
import net.neoforged.neoforge.items.IItemHandlerModifiable;
import net.neoforged.neoforge.event.RegisterCommandsEvent;
import net.neoforged.neoforge.event.entity.EntityTravelToDimensionEvent;
import net.neoforged.neoforge.event.entity.living.LivingDeathEvent;
import net.neoforged.neoforge.event.entity.player.AttackEntityEvent;
import net.neoforged.neoforge.event.entity.player.ItemEntityPickupEvent;
import net.neoforged.neoforge.event.entity.player.PlayerContainerEvent;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.entity.player.PlayerInteractEvent;
import net.neoforged.neoforge.event.level.BlockEvent;
import net.neoforged.neoforge.event.server.ServerStartingEvent;
import net.neoforged.neoforge.event.tick.PlayerTickEvent;
import net.neoforged.neoforge.network.PacketDistributor;

import java.io.IOException;
import java.util.Map;
import java.util.Set;

@EventBusSubscriber(modid = OalgoCraft.MOD_ID)
public final class CoreEvents {
    private static final Map<Integer, ResourceKey<Level>> ATTUNEMENT_DIMENSIONS = Map.of(
            7, ResourceKey.create(net.minecraft.core.registries.Registries.DIMENSION, ResourceLocation.fromNamespaceAndPath("oalgocraft", "age07")),
            9, ResourceKey.create(net.minecraft.core.registries.Registries.DIMENSION, ResourceLocation.fromNamespaceAndPath("oalgocraft", "age09")),
            13, ResourceKey.create(net.minecraft.core.registries.Registries.DIMENSION, ResourceLocation.fromNamespaceAndPath("oalgocraft", "age13")),
            14, ResourceKey.create(net.minecraft.core.registries.Registries.DIMENSION, ResourceLocation.fromNamespaceAndPath("oalgocraft", "age14")),
            15, ResourceKey.create(net.minecraft.core.registries.Registries.DIMENSION, ResourceLocation.fromNamespaceAndPath("oalgocraft", "age15")),
            16, ResourceKey.create(net.minecraft.core.registries.Registries.DIMENSION, ResourceLocation.fromNamespaceAndPath("oalgocraft", "age16"))
    );

    private CoreEvents() {
    }

    @SubscribeEvent
    public static void onServerStarting(ServerStartingEvent event) {
        AgeState.ensureObjective(event.getServer());
        QuestAgeProgression.loadUnlockMap();
        try {
            RulesManager.loadServer();
            RulesManager.logFallbackSummary();
        } catch (IOException | IllegalArgumentException e) {
            throw new IllegalStateException("OalgoCraft cannot start without a valid config/oalgocraft/ages.json", e);
        }
    }

    @SubscribeEvent
    public static void onLogin(PlayerEvent.PlayerLoggedInEvent event) {
        if (!(event.getEntity() instanceof ServerPlayer player)) return;
        int savedAge = AgeState.getAge(player); // New players receive Age 1; persisted scores survive death.
        int questAge = QuestAgeProgression.highestCompletedAge(player);
        if (questAge > savedAge) AgeState.setAge(player, questAge, true);
        if (questAge >= AgeState.MAX_AGE) player.getPersistentData().putBoolean("oalgocraft_boss_unlocked", true);
        PacketDistributor.sendToPlayer(player, new RulesSyncPayload(RulesManager.server().rules().rawJson()));
        AgeState.sync(player);
    }

    /** NeoForge copies only the PlayerPersisted sub-tag to the new player entity, so carry the boss flag over death. */
    @SubscribeEvent
    public static void onClone(PlayerEvent.Clone event) {
        if (event.getOriginal().getPersistentData().getBoolean("oalgocraft_boss_unlocked")) {
            event.getEntity().getPersistentData().putBoolean("oalgocraft_boss_unlocked", true);
        }
    }

    @SubscribeEvent
    public static void onRespawn(PlayerEvent.PlayerRespawnEvent event) {
        if (event.getEntity() instanceof ServerPlayer player) AgeState.sync(player);
    }

    @SubscribeEvent
    public static void onPlayerTick(PlayerTickEvent.Post event) {
        if (!(event.getEntity() instanceof ServerPlayer player)) return;
        // Using, placing, attacking, picking up and crafting locked items are refused by their own events; this
        // scan only catches items that arrive some other way (containers, commands, other mods), so every
        // 4 ticks is enough. Players are staggered by entity id so they are not all scanned on the same tick.
        if (((player.tickCount + player.getId()) & 3) != 0) return;
        ejectLockedInventory(player);
    }

    @SubscribeEvent
    public static void onPickup(ItemEntityPickupEvent.Pre event) {
        if (!(event.getPlayer() instanceof ServerPlayer player)) return;
        if (!AgeLock.isLocked(player, event.getItemEntity().getItem())) return;
        event.setCanPickup(TriState.FALSE);
        notifyLocked(player);
    }

    @SubscribeEvent
    public static void onRightClickItem(PlayerInteractEvent.RightClickItem event) {
        if (!(event.getEntity() instanceof ServerPlayer player)) return;
        ItemStack held = player.getItemInHand(event.getHand());
        if (isItem(held, "oalgocraft:singularity_catalyst")) {
            summonFinalBoss(player, held, event);
            return;
        }
        if (isAttunement(held)) {
            useAttunement(player, held, event);
            return;
        }
        if (AgeLock.isLocked(player, held)) cancelInteraction(event, player);
    }

    static boolean isInteractiveStation(BlockState state, Level level, BlockPos pos) {
        return state.hasBlockEntity()
                || state.is(BlockTags.ANVIL)
                || state.getBlock() instanceof AnvilBlock
                || state.getMenuProvider(level, pos) != null;
    }

    @SubscribeEvent
    public static void onRightClickBlock(PlayerInteractEvent.RightClickBlock event) {
        if (!(event.getEntity() instanceof ServerPlayer player)) return;
        if (AgeLock.isLocked(player, player.getItemInHand(event.getHand()))) {
            cancelInteraction(event, player);
            return;
        }
        // Machines / anvils / workstations from a later Age (e.g. found in structures or placed by a more advanced teammate) cannot be used.
        BlockState state = player.level().getBlockState(event.getPos());
        if (!isInteractiveStation(state, player.level(), event.getPos())) return; // only machines, anvils, and containers; doors, beds, buttons stay usable
        ItemStack blockItem = new ItemStack(state.getBlock().asItem());
        if (!blockItem.isEmpty() && AgeLock.isLocked(player, blockItem)) {
            cancelInteraction(event, player);
        }
    }

    @SubscribeEvent
    public static void onBlockPlace(BlockEvent.EntityPlaceEvent event) {
        if (!(event.getEntity() instanceof ServerPlayer player)) return;
        ItemStack placed = new ItemStack(event.getPlacedBlock().getBlock().asItem());
        if (!placed.isEmpty() && AgeLock.isLocked(player, placed)) {
            event.setCanceled(true);
            notifyLocked(player);
        }
    }

    @SubscribeEvent
    public static void onContainerOpen(PlayerContainerEvent.Open event) {
        if (event.getEntity() instanceof ServerPlayer player
                && event.getContainer() instanceof AnvilMenu
                && AgeLock.isLocked(player, new ItemStack(Items.ANVIL))) {
            player.closeContainer();
            notifyLocked(player);
        }
    }

    @SubscribeEvent
    public static void onLeftClickBlock(PlayerInteractEvent.LeftClickBlock event) {
        if (event.getEntity() instanceof ServerPlayer player && AgeLock.isLocked(player, player.getMainHandItem())) {
            event.setUseItem(TriState.FALSE);
            event.setCanceled(true);
            notifyLocked(player);
        }
    }

    @SubscribeEvent
    public static void onAttack(AttackEntityEvent event) {
        if (event.getEntity() instanceof ServerPlayer player && AgeLock.isLocked(player, player.getMainHandItem())) {
            event.setCanceled(true);
            notifyLocked(player);
        }
    }

    @SubscribeEvent
    public static void onBreak(BlockEvent.BreakEvent event) {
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

    @SubscribeEvent
    public static void onDimensionTravel(EntityTravelToDimensionEvent event) {
        if (!(event.getEntity() instanceof ServerPlayer player)) return;
        AgeRules rules = RulesManager.server().rules();
        int required = rules.dimensionAge(event.getDimension().location().toString());
        if (required > AgeState.getAge(player)) {
            event.setCanceled(true);
            notifyLocked(player);
        }
    }

    @SubscribeEvent
    public static void onFinalBossDeath(LivingDeathEvent event) {
        Entity entity = event.getEntity();
        if (entity.level().isClientSide || !entity.level().dimension().location().toString().equals("oalgocraft:age16")) return;
        if (!BuiltInRegistries.ENTITY_TYPE.getKey(entity.getType()).toString().equals("cataclysm:ender_guardian")) return;
        ItemEntity core = entity.spawnAtLocation(new ItemStack(BuiltInRegistries.ITEM.get(ResourceLocation.fromNamespaceAndPath("oalgocraft", "singularity_core"))));
        if (core != null) core.setUnlimitedLifetime();
    }

    /**
     * Items are never deleted: a locked stack goes to the ground at the player's feet, skips the toss event (another
     * mod cancelling it would lose the stack) and never despawns, since its owner can't pick it up until the Age is reached.
     */
    private static void dropPreserved(ServerPlayer player, ItemStack stack) {
        ItemEntity dropped = player.drop(stack, false, false);
        if (dropped != null) dropped.setUnlimitedLifetime();
    }

    /**
     * Runs every 4 ticks for every player (see onPlayerTick), so the player's Age and creative exemption are read once per call instead of
     * once per slot (each read is a scoreboard lookup), and players at the top Age skip the scan: every rule is
     * clamped to the highest Age when ages.json is parsed, so nothing can be locked for them.
     */
    /**
     * Curios' equipment slots, looked up by name so the core mod needs no compile dependency on Curios: NeoForge returns
     * the same capability for the same name and type (Curios creates "curios:item_handler" as a void IItemHandler
     * capability, checked in Curios 9.6.1). Without Curios installed, getCapability simply returns null.
     */
    private static final EntityCapability<IItemHandler, Void> CURIOS_ITEMS =
            EntityCapability.createVoid(ResourceLocation.fromNamespaceAndPath("curios", "item_handler"), IItemHandler.class);

    /** Accessories has its own slots next to Curios'; its API is only touched when the mod is present. */
    private static final boolean ACCESSORIES_LOADED = net.neoforged.fml.ModList.get().isLoaded("accessories");

    private static void ejectLockedInventory(ServerPlayer player) {
        com.oalgocraft.core.rules.ItemAges ages = RulesManager.server();
        AgeRules rules = ages.rules();
        if (player.isCreative() && rules.exemptCreative()) return;
        int playerAge = AgeState.getAge(player);
        if (playerAge >= rules.maxAge()) return;
        Inventory inventory = player.getInventory();
        boolean found = false;
        for (int i = 0; i < inventory.getContainerSize(); i++) {
            ItemStack stack = inventory.getItem(i);
            if (stack.isEmpty() || ages.age(stack) <= playerAge) continue;
            ItemStack preserved = stack.copy();
            stack.setCount(0);
            dropPreserved(player, preserved);
            found = true;
        }
        IItemHandler curios = player.getCapability(CURIOS_ITEMS);
        if (curios != null) {
            for (int i = 0; i < curios.getSlots(); i++) {
                ItemStack stack = curios.getStackInSlot(i);
                if (stack.isEmpty() || ages.age(stack) <= playerAge) continue;
                // extractItem lets Curios run its unequip hooks; a slot that refuses (e.g. Curse of Binding) is
                // cleared directly when the handler allows it, so a sealed item can't stay worn.
                ItemStack removed = curios.extractItem(i, stack.getCount(), false);
                if (removed.isEmpty() && curios instanceof IItemHandlerModifiable modifiable) {
                    removed = stack.copy();
                    modifiable.setStackInSlot(i, ItemStack.EMPTY);
                }
                if (removed.isEmpty()) continue;
                dropPreserved(player, removed);
                found = true;
            }
        }
        if (ACCESSORIES_LOADED) {
            final int age = playerAge;
            found |= com.oalgocraft.core.compat.AccessoriesCompat.eject(player, stack -> ages.age(stack) > age,
                    stack -> dropPreserved(player, stack));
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
        }
        notifyLocked(player);
    }

    private static void notifyLocked(ServerPlayer player) {
        long now = player.level().getGameTime();
        long previous = player.getPersistentData().getLong("oalgocraft_last_lock_notice");
        if (now - previous < 20) return;
        player.getPersistentData().putLong("oalgocraft_last_lock_notice", now);
        player.sendSystemMessage(Component.literal("This item is sealed by your Age. Complete the current chapter to unlock it."));
    }

    private static boolean isItem(ItemStack stack, String id) {
        return !stack.isEmpty() && BuiltInRegistries.ITEM.getKey(stack.getItem()).toString().equals(id);
    }

    private static boolean isAttunement(ItemStack stack) {
        return !stack.isEmpty() && BuiltInRegistries.ITEM.getKey(stack.getItem()).getPath().startsWith("attunement_age");
    }

    private static void useAttunement(ServerPlayer player, ItemStack stack, PlayerInteractEvent.RightClickItem event) {
        int age = Integer.parseInt(BuiltInRegistries.ITEM.getKey(stack.getItem()).getPath().substring("attunement_age".length()));
        ResourceKey<Level> key = ATTUNEMENT_DIMENSIONS.get(age);
        if (key == null) return;
        ResourceKey<Level> target = player.level().dimension().equals(key) ? Level.OVERWORLD : key;
        int required = target == Level.OVERWORLD ? 1 : RulesManager.server().rules().dimensionAge(target.location().toString());
        if (required > AgeState.getAge(player)) {
            cancelInteraction(event, player);
            return;
        }
        ServerLevel destination = player.getServer().getLevel(target);
        if (destination == null) {
            player.sendSystemMessage(Component.literal("That frontier is not available in this world."));
            event.setCanceled(true);
            return;
        }
        BlockPos spawn = destination.getSharedSpawnPos();
        // Level.getHeight answers the minimum build height for chunks that are not loaded yet: generate the arrival chunk first.
        destination.getChunk(spawn.getX() >> 4, spawn.getZ() >> 4);
        int y = destination.getHeight(Heightmap.Types.MOTION_BLOCKING_NO_LEAVES, spawn.getX(), spawn.getZ());
        if (y <= destination.getMinBuildHeight() + 2) {
            // Void column (e.g. between the Fractured Realm's floating islands): build a landing pad instead of a fall.
            y = Math.max(destination.getSeaLevel() + 1, 80);
            BlockState pad = net.minecraft.world.level.block.Blocks.OBSIDIAN.defaultBlockState();
            for (int dx = -2; dx <= 2; dx++) for (int dz = -2; dz <= 2; dz++) {
                BlockPos padPos = new BlockPos(spawn.getX() + dx, y - 1, spawn.getZ() + dz);
                if (destination.getBlockState(padPos).isAir()) destination.setBlockAndUpdate(padPos, pad);
            }
            y -= 1; // the player is placed at y + 1, i.e. standing on the pad
        }
        player.teleportTo(destination, spawn.getX() + 0.5, y + 1, spawn.getZ() + 0.5, Set.of(), player.getYRot(), player.getXRot());
        player.sendSystemMessage(Component.literal(target == Level.OVERWORLD ? "Returned to the Overworld." : "Attunement carried you to " + target.location() + "."));
        event.setCanceled(true);
        event.setCancellationResult(InteractionResult.SUCCESS);
    }

    private static void summonFinalBoss(ServerPlayer player, ItemStack catalyst, PlayerInteractEvent.RightClickItem event) {
        event.setCanceled(true);
        event.setCancellationResult(InteractionResult.FAIL);
        if (!player.getPersistentData().getBoolean("oalgocraft_boss_unlocked")) {
            player.sendSystemMessage(Component.literal("Complete the Age of Singularity chapter before using this catalyst."));
            return;
        }
        if (AgeState.getAge(player) < 16 || !player.level().dimension().location().toString().equals("oalgocraft:age16")) {
            player.sendSystemMessage(Component.literal("The catalyst only works in the Singularity arena."));
            return;
        }
        if (!hasAllRelics(player)) {
            player.sendSystemMessage(Component.literal("The catalyst needs all sixteen Age relics in your inventory."));
            return;
        }
        // Suppressed: the player should only see the guardian awakening, not the internal "Summoned new ..." feedback.
        CommandSourceStack source = player.createCommandSourceStack().withPermission(4).withSuppressedOutput();
        int result;
        try {
            result = player.getServer().getCommands().getDispatcher()
                    .execute("summon cataclysm:ender_guardian ~ ~1 ~ {CustomName:'\"The Singularity\"',CustomNameVisible:1b,PersistenceRequired:1b,"
                            + "attributes:[{id:\"minecraft:generic.max_health\",base:4000.0d},{id:\"minecraft:generic.attack_damage\",base:60.0d},"
                            + "{id:\"minecraft:generic.armor\",base:30.0d},{id:\"minecraft:generic.armor_toughness\",base:20.0d},"
                            + "{id:\"minecraft:generic.knockback_resistance\",base:1.0d}],Health:4000.0f}", source);
        } catch (CommandSyntaxException exception) {
            result = 0;
        }
        if (result <= 0) {
            player.sendSystemMessage(Component.literal("The final guardian could not be summoned here."));
            return;
        }
        removeAllRelics(player);
        catalyst.shrink(1);
        player.sendSystemMessage(Component.literal("The Singularity guardian has awakened."));
        event.setCancellationResult(InteractionResult.SUCCESS);
    }

    private static boolean hasAllRelics(ServerPlayer player) {
        for (int age = 1; age <= 16; age++) {
            String id = "oalgocraft:relic_" + com.oalgocraft.core.progression.AgeKeys.key(age);
            if (countItem(player.getInventory(), id) < 1) return false;
        }
        return true;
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
