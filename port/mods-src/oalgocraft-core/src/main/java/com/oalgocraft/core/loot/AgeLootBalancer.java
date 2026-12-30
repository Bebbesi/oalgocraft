package com.oalgocraft.core.loot;

import com.oalgocraft.core.progression.AgeState;
import com.oalgocraft.core.rules.ItemAges;
import com.oalgocraft.core.rules.RulesManager;
import it.unimi.dsi.fastutil.objects.ObjectArrayList;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.Container;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemStackTemplate;
import net.minecraft.world.item.component.BundleContents;
import net.minecraft.world.item.component.ItemContainerContents;
import net.minecraft.world.level.storage.loot.LootContext;
import net.minecraft.world.level.storage.loot.LootParams;
import net.minecraft.world.level.storage.loot.LootTable;
import net.minecraft.world.level.storage.loot.parameters.LootContextParams;
import net.minecraft.world.phys.Vec3;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Random;
import java.util.Set;

/**
 * Engine-level Age-gated &amp; balanced chest loot filter.
 * <p>
 * Runs at {@link LootTable#fill(Container, LootParams, long)} after all pools and Global Loot Modifiers
 * have generated raw {@link ItemStack}s, guaranteeing:
 * <ol>
 *   <li>Hard Age cap: no item (or nested bundle/shulker item) above the resolved player's Age ever spawns.</li>
 *   <li>No banned progression relics, attunement keys, debug items, or spam guide books.</li>
 *   <li>Controlled chest density (e.g. 4–7 stacks in 27-slot chests, max 2 stacks per non-vanilla mod namespace,
 *       capped modded ratio and stack count scaling).</li>
 *   <li>Curated Age-appropriate fallback items when strict Age filtering stripped over-age loot from a non-empty chest.</li>
 * </ol>
 */
public final class AgeLootBalancer {
    private static final double PLAYER_SEARCH_RADIUS = 64.0;
    private static final int MAX_CONTAINER_DEPTH = 4;
    private static final ThreadLocal<Boolean> BYPASS_DIRECT_GUARD = new ThreadLocal<>();

    public static boolean enterDirectBypass() {
        boolean prev = Boolean.TRUE == BYPASS_DIRECT_GUARD.get();
        BYPASS_DIRECT_GUARD.set(Boolean.TRUE);
        return prev;
    }

    public static void exitDirectBypass(boolean prev) {
        if (prev) {
            BYPASS_DIRECT_GUARD.set(Boolean.TRUE);
        } else {
            BYPASS_DIRECT_GUARD.remove();
        }
    }

    public static boolean isDirectBypassed() {
        return Boolean.TRUE == BYPASS_DIRECT_GUARD.get();
    }

    /** Pure-Java representation of a loot stack for deterministic unit testing without MC bootstrap. */
    public record LootEntry(String itemId, int count, int effectiveAge, boolean banned, int sourceIndex) {
        public String namespace() {
            int colon = itemId.indexOf(':');
            return colon > 0 ? itemId.substring(0, colon) : "minecraft";
        }
    }

    /** Result of pure balancing: selected source entries (with scaled counts) + any fallback items to synthesize. */
    public record BalanceResult(
            List<LootEntry> kept,
            List<LootEntry> fallbacks,
            int removedByAgeOrBan,
            int trimmedByVolume
    ) {
    }

    private AgeLootBalancer() {
    }

    /**
     * Resolves the target player Age for a chest fill:
     * {@code THIS_ENTITY} (if {@link ServerPlayer}) -> nearest {@link ServerPlayer} within 64 blocks of
     * {@code ORIGIN} -> {@link AgeState#MIN_AGE} (1) so unowned/worldgen chests never leak futuristic loot.
     */
    public static int resolveTargetAge(LootParams params) {
        if (params == null) return AgeState.MIN_AGE;
        Entity entity = params.contextMap().get(LootContextParams.THIS_ENTITY);
        if (entity instanceof ServerPlayer sp) {
            return AgeState.getAge(sp);
        }
        Vec3 origin = params.contextMap().get(LootContextParams.ORIGIN);
        ServerLevel level = params.getLevel();
        if (origin != null && level != null) {
            Player nearest = level.getNearestPlayer(origin.x, origin.y, origin.z, PLAYER_SEARCH_RADIUS, false);
            if (nearest instanceof ServerPlayer sp) {
                return AgeState.getAge(sp);
            }
        }
        return AgeState.MIN_AGE;
    }

    /** Resolves target player Age from a {@link LootContext} (used for direct {@code getRandomItems} callers). */
    public static int resolveTargetAge(LootContext context) {
        if (context == null) return AgeState.MIN_AGE;
        Entity entity = context.getOptional(LootContextParams.THIS_ENTITY);
        if (entity instanceof ServerPlayer sp) {
            return AgeState.getAge(sp);
        }
        Vec3 origin = context.getOptional(LootContextParams.ORIGIN);
        ServerLevel level = context.getLevel();
        if (origin != null && level != null) {
            Player nearest = level.getNearestPlayer(origin.x, origin.y, origin.z, PLAYER_SEARCH_RADIUS, false);
            if (nearest instanceof ServerPlayer sp) {
                return AgeState.getAge(sp);
            }
        }
        return AgeState.MIN_AGE;
    }

    /**
     * Returns true ONLY for chest, archaeology, or trial vault loot table IDs (never block, mob, or fishing drops).
     */
    public static boolean isDirectGuardedTable(String tableId) {
        if (tableId == null || tableId.isEmpty()) return false;
        int colon = tableId.indexOf(':');
        String path = colon >= 0 ? tableId.substring(colon + 1) : tableId;
        return isDirectGuardedPath(path);
    }

    /** Zero-alloc path check for direct {@code getRandomItems} callers. */
    public static boolean isDirectGuardedPath(String path) {
        if (path == null || path.isEmpty()) return false;
        int firstSlash = path.indexOf('/');
        if (firstSlash < 0) return false;
        switch (path.charAt(0)) {
            case 'c':
                if (path.startsWith("chests/")) return true;
                break;
            case 'a':
                if (path.startsWith("archaeology/")) return true;
                break;
            case 'v':
                if (path.startsWith("vault/")) return true;
                break;
            case 'g':
                if (path.startsWith("gameplay/vault")) return true;
                break;
            default:
                break;
        }
        // Any nested "/chests/", "/archaeology/", or "/vault/" requires a second slash.
        if (path.indexOf('/', firstSlash + 1) < 0) {
            return false;
        }
        return path.contains("/chests/")
                || path.contains("/archaeology/")
                || path.contains("/vault/");
    }

    private static final int BANNED_BIT = 0x4000_0000;
    private static final int AGE_MASK = 0x3FFF_FFFF;

    private static int inspectStack(ItemStack stack, ItemAges ages, LootBalanceConfig config, int depth, boolean checkAge) {
        if (stack == null || stack.isEmpty()) return 0;
        int maxAge = checkAge ? ages.age(stack) : 0;
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        int banned = (key != null && config.isBanned(key.toString())) ? BANNED_BIT : 0;
        if (depth >= MAX_CONTAINER_DEPTH) return banned | (maxAge & AGE_MASK);

        ItemContainerContents container = stack.get(DataComponents.CONTAINER);
        if (container != null) {
            for (ItemStackTemplate tpl : container.nonEmptyItems()) {
                if (banned != 0 && !checkAge) break;
                int sub = inspectStack(tpl.create(), ages, config, depth + 1, checkAge);
                banned |= (sub & BANNED_BIT);
                int subAge = sub & AGE_MASK;
                if (subAge > maxAge) maxAge = subAge;
            }
        }
        BundleContents bundle = stack.get(DataComponents.BUNDLE_CONTENTS);
        if (bundle != null && (banned == 0 || checkAge)) {
            for (ItemStackTemplate tpl : bundle.items()) {
                if (banned != 0 && !checkAge) break;
                int sub = inspectStack(tpl.create(), ages, config, depth + 1, checkAge);
                banned |= (sub & BANNED_BIT);
                int subAge = sub & AGE_MASK;
                if (subAge > maxAge) maxAge = subAge;
            }
        }
        return banned | (maxAge & AGE_MASK);
    }

    /**
     * In-place Age + ban filter for direct {@code LootTable#getRandomItems(LootContext)} callers such as
     * {@code VaultBlockEntity} (Trial Vaults), {@code BrushableBlockEntity} (Archaeology), and chest loot bags.
     * Preserves single-item drop counts (no inflation/truncation), replacing with 1 Age-appropriate fallback only
     * if filtering stripped all items from a non-empty roll.
     */
    public static void balanceDirectInPlace(ObjectArrayList<ItemStack> items, LootContext context, LootTable table) {
        LootBalanceConfig config = LootBalanceConfig.current();
        if (!config.enabled() || items == null || items.isEmpty() || table == null) {
            return;
        }
        Identifier id = table.getLootTableId();
        if (id == null || !isDirectGuardedPath(id.getPath())) {
            return;
        }
        String tableId = id.toString();
        if (config.isExemptTable(tableId)) {
            return;
        }
        int targetAge = Math.max(AgeState.MIN_AGE, Math.min(AgeState.MAX_AGE, resolveTargetAge(context)));
        ItemAges ages = RulesManager.server();
        boolean strictAge = config.strictAgeGate();
        int removed = 0;
        for (int i = items.size() - 1; i >= 0; i--) {
            ItemStack stack = items.get(i);
            if (stack == null || stack.isEmpty()) continue;
            int flags = inspectStack(stack, ages, config, 0, strictAge);
            if ((flags & BANNED_BIT) != 0 || (strictAge && (flags & AGE_MASK) > targetAge)) {
                items.remove(i);
                removed++;
            }
        }
        if (removed > 0 && items.isEmpty()) {
            List<LootBalanceConfig.FallbackEntry> pool = config.fallbackPoolForAge(targetAge);
            if (!pool.isEmpty()) {
                int startIdx = context != null ? context.getRandom().nextInt(pool.size()) : 0;
                ItemStack chosen = selectFallbackEntry(pool, startIdx, fb -> {
                    if (config.isBanned(fb.itemId())) return null;
                    Identifier fbId = Identifier.tryParse(fb.itemId());
                    if (fbId == null) return null;
                    Item item = BuiltInRegistries.ITEM.getOptional(fbId).orElse(null);
                    if (item == null) return null;
                    int count = fb.minCount() == fb.maxCount()
                            ? fb.minCount()
                            : fb.minCount() + (context != null ? context.getRandom().nextInt(fb.maxCount() - fb.minCount() + 1) : 0);
                    ItemStack stack = new ItemStack(item, clampFallbackCount(count, item.getDefaultMaxStackSize()));
                    if (stack.isEmpty() || (config.strictAgeGate() && ages.age(stack) > targetAge)) return null;
                    return stack;
                });
                if (chosen != null) {
                    items.add(chosen);
                }
            }
        }
    }

    /**
     * Scans {@code pool} starting at {@code startIndex} (wrapping modulo size) and returns the first
     * non-null resolved candidate so a single missing, banned, or over-age fallback entry does not
     * leave a Trial Vault or Archaeology roll completely empty.
     */
    static <T> T selectFallbackEntry(
            List<LootBalanceConfig.FallbackEntry> pool,
            int startIndex,
            java.util.function.Function<LootBalanceConfig.FallbackEntry, T> resolver) {
        if (pool == null || pool.isEmpty() || resolver == null) return null;
        int n = pool.size();
        int base = Math.floorMod(startIndex, n);
        for (int i = 0; i < n; i++) {
            LootBalanceConfig.FallbackEntry entry = pool.get((base + i) % n);
            if (entry == null) continue;
            T resolved = resolver.apply(entry);
            if (resolved != null) return resolved;
        }
        return null;
    }

    /** Computes the maximum Age across this stack and any nested container/bundle contents (recursively). */
    public static int effectiveAge(ItemStack stack, ItemAges ages, int depth) {
        if (stack == null || stack.isEmpty()) return 0;
        int maxAge = ages.age(stack);
        if (depth >= MAX_CONTAINER_DEPTH) return maxAge;

        ItemContainerContents container = stack.get(DataComponents.CONTAINER);
        if (container != null) {
            for (ItemStackTemplate tpl : container.nonEmptyItems()) {
                int nested = effectiveAge(tpl.create(), ages, depth + 1);
                if (nested > maxAge) maxAge = nested;
            }
        }
        BundleContents bundle = stack.get(DataComponents.BUNDLE_CONTENTS);
        if (bundle != null) {
            for (ItemStackTemplate tpl : bundle.items()) {
                int nested = effectiveAge(tpl.create(), ages, depth + 1);
                if (nested > maxAge) maxAge = nested;
            }
        }
        return maxAge;
    }

    /** Checks whether this stack or any nested container/bundle item matches a banned pattern. */
    public static boolean isBannedRecursive(ItemStack stack, LootBalanceConfig config, int depth) {
        if (stack == null || stack.isEmpty()) return false;
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        if (key != null && config.isBanned(key.toString())) return true;
        if (depth >= MAX_CONTAINER_DEPTH) return false;

        ItemContainerContents container = stack.get(DataComponents.CONTAINER);
        if (container != null) {
            for (ItemStackTemplate tpl : container.nonEmptyItems()) {
                if (isBannedRecursive(tpl.create(), config, depth + 1)) return true;
            }
        }
        BundleContents bundle = stack.get(DataComponents.BUNDLE_CONTENTS);
        if (bundle != null) {
            for (ItemStackTemplate tpl : bundle.items()) {
                if (isBannedRecursive(tpl.create(), config, depth + 1)) return true;
            }
        }
        return false;
    }

    /** Runtime entry point called from {@link com.oalgocraft.core.mixin.LootTableAgeBalanceMixin}. */
    public static ObjectArrayList<ItemStack> balance(
            ObjectArrayList<ItemStack> rawItems,
            Container container,
            LootParams params,
            LootTable table,
            long seed
    ) {
        LootBalanceConfig config = LootBalanceConfig.current();
        if (!config.enabled() || rawItems == null || rawItems.isEmpty()) {
            return rawItems;
        }
        String tableId = "";
        if (table != null) {
            Identifier id = table.getLootTableId();
            if (id != null) tableId = id.toString();
        }
        if (config.isExemptTable(tableId)) {
            return rawItems;
        }
        int targetAge = resolveTargetAge(params);
        int containerSize = container != null ? container.getContainerSize() : 27;
        return balanceForAge(rawItems, targetAge, containerSize, tableId, config, seed);
    }

    /** Balances a raw list of {@link ItemStack}s for an explicit target Age (also used by {@code /oalgocraft loot inspect}). */
    public static ObjectArrayList<ItemStack> balanceForAge(
            ObjectArrayList<ItemStack> rawItems,
            int targetAge,
            int containerSize,
            String tableId,
            LootBalanceConfig config,
            long seed
    ) {
        if (!config.enabled() || rawItems == null || rawItems.isEmpty() || config.isExemptTable(tableId)) {
            return rawItems;
        }
        ItemAges ages = RulesManager.server();
        List<LootEntry> entries = new ArrayList<>(rawItems.size());
        for (int i = 0; i < rawItems.size(); i++) {
            ItemStack stack = rawItems.get(i);
            if (stack == null || stack.isEmpty()) continue;
            Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
            String itemId = key != null ? key.toString() : "minecraft:air";
            int flags = inspectStack(stack, ages, config, 0, true);
            int effAge = flags & AGE_MASK;
            boolean banned = (flags & BANNED_BIT) != 0;
            entries.add(new LootEntry(itemId, stack.getCount(), effAge, banned, i));
        }

        BalanceResult res = balanceEntries(entries, targetAge, containerSize, tableId, config, seed);
        ObjectArrayList<ItemStack> out = new ObjectArrayList<>(res.kept().size() + res.fallbacks().size());
        for (LootEntry e : res.kept()) {
            ItemStack orig = rawItems.get(e.sourceIndex());
            if (orig.getCount() != e.count()) {
                ItemStack copy = orig.copy();
                copy.setCount(Math.max(1, Math.min(e.count(), copy.getMaxStackSize())));
                out.add(copy);
            } else {
                out.add(orig);
            }
        }
        int clampedAge = Math.max(AgeState.MIN_AGE, Math.min(AgeState.MAX_AGE, targetAge));
        for (LootEntry fb : res.fallbacks()) {
            Identifier id = Identifier.tryParse(fb.itemId());
            if (id == null) continue;
            Item item = BuiltInRegistries.ITEM.getOptional(id).orElse(null);
            if (item == null) continue;
            ItemStack stack = new ItemStack(item, clampFallbackCount(fb.count(), item.getDefaultMaxStackSize()));
            if (!stack.isEmpty() && (!config.strictAgeGate() || ages.age(stack) <= clampedAge)) {
                out.add(stack);
            }
        }
        return out;
    }

    static int clampFallbackCount(int requestedCount, int maxStackSize) {
        int safeMax = Math.max(1, maxStackSize);
        return Math.max(1, Math.min(requestedCount, safeMax));
    }

    /**
     * Pure deterministic balancing algorithm (zero MC dependencies, fully unit-testable).
     */
    public static BalanceResult balanceEntries(
            List<LootEntry> rawEntries,
            int targetAge,
            int containerSize,
            String tableId,
            LootBalanceConfig config,
            long seed
    ) {
        if (!config.enabled() || rawEntries == null || rawEntries.isEmpty() || config.isExemptTable(tableId)) {
            return new BalanceResult(rawEntries == null ? List.of() : List.copyOf(rawEntries), List.of(), 0, 0);
        }
        int clampedAge = Math.max(AgeState.MIN_AGE, Math.min(AgeState.MAX_AGE, targetAge));
        Random rng = new Random(seed ^ (tableId != null ? tableId.hashCode() * 0x9E3779B97F4A7C15L : 0x517CC1B727220A95L));

        // 1. Strict Age Gate + Banned Items
        List<LootEntry> allowedVanilla = new ArrayList<>();
        List<LootEntry> allowedModded = new ArrayList<>();
        int removedByAgeOrBan = 0;
        for (LootEntry e : rawEntries) {
            if (e.banned() || config.isBanned(e.itemId()) || (config.strictAgeGate() && e.effectiveAge() > clampedAge)) {
                removedByAgeOrBan++;
                continue;
            }
            if ("minecraft".equals(e.namespace())) {
                allowedVanilla.add(e);
            } else {
                allowedModded.add(e);
            }
        }

        // 2. Volume & Density Caps
        int[] range = config.targetRangeForContainer(containerSize);
        int minTarget = range[0];
        int maxTarget = range[1];
        int targetCap = minTarget >= maxTarget
                ? maxTarget
                : minTarget + rng.nextInt(maxTarget - minTarget + 1);

        shuffleDeterministic(allowedVanilla, rng);
        shuffleDeterministic(allowedModded, rng);

        int maxModded = allowedVanilla.isEmpty()
                ? targetCap
                : (config.maxModdedStackRatio() <= 0.0
                        ? 0
                        : Math.max(1, (int) Math.floor(targetCap * config.maxModdedStackRatio())));

        List<LootEntry> kept = new ArrayList<>(targetCap);
        Map<String, Integer> perModCount = new HashMap<>();
        int moddedChosen = 0;

        // Pick modded entries up to maxModded & maxStacksPerModNamespace
        for (LootEntry e : allowedModded) {
            if (kept.size() >= targetCap || moddedChosen >= maxModded) break;
            String ns = e.namespace();
            int used = perModCount.getOrDefault(ns, 0);
            if (used >= config.maxStacksPerModNamespace()) continue;
            perModCount.put(ns, used + 1);
            moddedChosen++;
            kept.add(scaleEntry(e, config));
        }

        // Fill remaining slots with vanilla entries
        for (LootEntry e : allowedVanilla) {
            if (kept.size() >= targetCap) break;
            kept.add(scaleEntry(e, config));
        }

        // If still under minTarget and more modded entries remain (respecting per-mod cap & non-zero modded ratio), top up
        if (kept.size() < minTarget && maxModded > 0) {
            for (LootEntry e : allowedModded) {
                if (kept.size() >= minTarget) break;
                if (containsSourceIndex(kept, e.sourceIndex())) continue;
                String ns = e.namespace();
                int used = perModCount.getOrDefault(ns, 0);
                if (used >= config.maxStacksPerModNamespace()) continue;
                perModCount.put(ns, used + 1);
                kept.add(scaleEntry(e, config));
            }
        }

        int totalAllowed = allowedVanilla.size() + allowedModded.size();
        int trimmedByVolume = Math.max(0, totalAllowed - kept.size());

        // 3. Curated Age-Appropriate Fallback Pool (only when strict Age filtering stripped items & chest is sparse)
        List<LootEntry> fallbacks = new ArrayList<>();
        if (removedByAgeOrBan > 0 && kept.size() < config.minStacksIfNonEmpty()) {
            List<LootBalanceConfig.FallbackEntry> pool = new ArrayList<>(config.fallbackPoolForAge(clampedAge));
            shuffleDeterministic(pool, rng);
            Set<String> presentIds = HashSet.newHashSet(kept.size() + 8);
            for (LootEntry e : kept) presentIds.add(e.itemId());

            int desiredMin = Math.min(maxTarget, Math.max(config.minStacksIfNonEmpty(), Math.min(4, config.minStacksIfNonEmpty() + rng.nextInt(3))));
            for (LootBalanceConfig.FallbackEntry fb : pool) {
                if (kept.size() + fallbacks.size() >= desiredMin) break;
                if (presentIds.contains(fb.itemId()) || config.isBanned(fb.itemId())) continue;
                int count = fb.minCount() == fb.maxCount()
                        ? fb.minCount()
                        : fb.minCount() + rng.nextInt(fb.maxCount() - fb.minCount() + 1);
                fallbacks.add(new LootEntry(fb.itemId(), count, clampedAge, false, -1));
                presentIds.add(fb.itemId());
            }
        }

        return new BalanceResult(kept, fallbacks, removedByAgeOrBan, trimmedByVolume);
    }

    private static LootEntry scaleEntry(LootEntry e, LootBalanceConfig config) {
        if (e.count() <= 1) return e;
        int scaled = Math.max(1, Math.min(config.maxStackCount(), (int) Math.round(e.count() * config.stackCountScale())));
        if (scaled == e.count()) return e;
        return new LootEntry(e.itemId(), scaled, e.effectiveAge(), e.banned(), e.sourceIndex());
    }

    private static boolean containsSourceIndex(List<LootEntry> list, int sourceIndex) {
        for (int i = 0, n = list.size(); i < n; i++) {
            if (list.get(i).sourceIndex() == sourceIndex) return true;
        }
        return false;
    }

    private static <T> void shuffleDeterministic(List<T> list, Random rng) {
        for (int i = list.size() - 1; i > 0; i--) {
            int j = rng.nextInt(i + 1);
            T tmp = list.get(i);
            list.set(i, list.get(j));
            list.set(j, tmp);
        }
    }
}
