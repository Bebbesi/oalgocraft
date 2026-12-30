package com.oalgocraft.core.rules;

import com.oalgocraft.core.progression.AgeState;
import com.oalgocraft.core.sync.ClientState;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;

/** Shared lock predicate and player-facing sealed-item messages used by server events and client presentation. */
public final class AgeLock {
    public static final String SEALED_NOTICE_KEY = "message.oalgocraft.sealed_item";
    public static final String SEALED_NOTICE_FALLBACK =
            "Sealed until your Age unlocks it — you can store it for later, but cannot craft, equip, or use it yet.";
    public static final String REQUIRES_AGE_KEY = "tooltip.oalgocraft.requires_age";
    public static final String REQUIRES_AGE_FALLBACK = "Requires the %s";
    public static final String SEALED_STORAGE_HINT_KEY = "tooltip.oalgocraft.sealed_storage_hint";
    public static final String SEALED_STORAGE_HINT_FALLBACK =
            "Can be stored for later; cannot craft, equip, or use yet.";

    private AgeLock() {
    }

    public static int requiredAge(Player player, ItemStack stack) {
        if (stack == null || stack.isEmpty()) return 0;
        boolean clientSide = player.level().isClientSide();
        ItemAges ages = RulesManager.forSide(clientSide);
        AgeRules rules = ages.rules();
        if (player.isCreative() && rules.exemptCreative()) return 0;
        return ages.age(stack);
    }

    public static int requiredAge(Player player, Item item) {
        if (item == null || item == Items.AIR) return 0;
        boolean clientSide = player.level().isClientSide();
        ItemAges ages = RulesManager.forSide(clientSide);
        AgeRules rules = ages.rules();
        if (player.isCreative() && rules.exemptCreative()) return 0;
        return ages.age(item);
    }

    public static int playerAge(Player player) {
        if (player.level().isClientSide()) return ClientState.age();
        if (player instanceof net.minecraft.server.level.ServerPlayer serverPlayer) {
            return AgeState.getAge(serverPlayer);
        }
        return AgeState.MIN_AGE;
    }

    public static boolean isLocked(Player player, ItemStack stack) {
        if (stack == null || stack.isEmpty()) return false;
        boolean clientSide = player.level().isClientSide();
        ItemAges ages = RulesManager.forSide(clientSide);
        AgeRules rules = ages.rules();
        if (player.isCreative() && rules.exemptCreative()) return false;
        int current = playerAge(player, clientSide);
        if (current >= rules.maxAge()) return false;
        return ages.age(stack) > current;
    }

    public static boolean isLocked(Player player, Item item) {
        if (item == null || item == Items.AIR) return false;
        boolean clientSide = player.level().isClientSide();
        ItemAges ages = RulesManager.forSide(clientSide);
        AgeRules rules = ages.rules();
        if (player.isCreative() && rules.exemptCreative()) return false;
        int current = playerAge(player, clientSide);
        if (current >= rules.maxAge()) return false;
        return ages.age(item) > current;
    }

    private static int playerAge(Player player, boolean clientSide) {
        if (clientSide) return ClientState.age();
        if (player instanceof net.minecraft.server.level.ServerPlayer serverPlayer) {
            return AgeState.getAge(serverPlayer);
        }
        return AgeState.MIN_AGE;
    }

    public static boolean isLocked(Player player, ItemStack stack, int age) {
        return requiredAge(player, stack) > age;
    }
}
