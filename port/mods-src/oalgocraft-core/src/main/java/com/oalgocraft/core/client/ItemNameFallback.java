package com.oalgocraft.core.client;

import net.minecraft.locale.Language;
import net.minecraft.network.chat.CommonComponents;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.MutableComponent;
import net.minecraft.network.chat.contents.TranslatableContents;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.level.block.Block;

import java.util.concurrent.ConcurrentHashMap;

/**
 * Client-side display-name fallback for MC 26.4 items whose {@code item.<ns>.<path>} translation
 * key is missing from the loaded language table.
 *
 * <p>Since MC 1.21.2, {@code Item.<init>} defaults every item (including {@link BlockItem}s whose
 * {@code Item.Properties} omitted {@code useBlockDescriptionPrefix()}) to {@code item.<ns>.<id>},
 * while 1.21.1-era mod lang files often define only {@code block.<ns>.<block_id>}. This helper:
 * <ol>
 *   <li>Returns {@code original} untouched whenever the key already exists in {@link Language},
 *       already carries an explicit fallback, or client resource packs have not loaded yet.</li>
 *   <li>For {@link BlockItem}s, falls back to {@code block.getDescriptionId()} (or the block's
 *       custom translatable {@code block.getName()}) when translated in the active language.</li>
 *   <li>Otherwise, if the missing key starts with {@code item.}, falls back to the matching
 *       {@code block.<ns>.<path>} key when present.</li>
 *   <li>Finally, for argument-less {@code item.<ns>.<path>} / {@code block.<ns>.<path>} keys
 *       missing from all lang files (e.g. {@code item.cataclysm.blazing_bone}), attaches a
 *       humanized title-case fallback via {@link Component#translatableWithFallback} while
 *       preserving the original translation key, style, and siblings.</li>
 * </ol>
 *
 * <p>Uses only common Minecraft types (no {@code net.minecraft.client.*} references) and reads
 * only immutable/thread-safe {@link Language} state.
 */
public final class ItemNameFallback {
    private static final String ITEM_PREFIX = "item.";
    private static final String BLOCK_PREFIX = "block.";
    private static final int MAX_CACHE_ENTRIES = 32_768;

    private record BlockItemTargetEntry(String sourceKey, ResolvedTarget target) {
    }

    private record ResolvedTarget(String key, String fallback, Object[] overrideArgs) {
        static final ResolvedTarget NONE = new ResolvedTarget(null, null, null);
    }

    private static final class LangCache {
        final Language language;
        final ConcurrentHashMap<String, ResolvedTarget> targetByKey = new ConcurrentHashMap<>();
        final ConcurrentHashMap<Item, BlockItemTargetEntry> targetByBlockItem = new ConcurrentHashMap<>();

        LangCache(Language language) {
            this.language = language;
        }
    }

    private static volatile LangCache langCache;

    private ItemNameFallback() {
    }

    private static LangCache cacheFor(Language lang) {
        LangCache current = langCache;
        if (current != null && current.language == lang) {
            return current;
        }
        LangCache fresh = new LangCache(lang);
        langCache = fresh;
        return fresh;
    }

    static void clearCacheForTesting() {
        langCache = null;
    }

    public static Component resolve(Item item, Component original) {
        if (original == null || !(original.getContents() instanceof TranslatableContents tc)) {
            return original;
        }
        if (tc.getFallback() != null) {
            return original;
        }
        String key = tc.getKey();
        if (key == null || (!key.startsWith(ITEM_PREFIX) && !key.startsWith(BLOCK_PREFIX))) {
            return original;
        }
        Language lang = Language.getInstance();
        if (lang == null || lang == Language.DEFAULT_INSTANCE) {
            return original;
        }
        return resolveWithLanguage(item, original, tc, lang);
    }

    /**
     * Resolves missing translation keys and defensively copies any returned {@link MutableComponent}
     * that still aliases {@code original}.
     *
     * <p>In MC 26.4, {@code Item.getName(ItemStack)} returns the shared singleton
     * {@link MutableComponent} stored in {@code DataComponents.ITEM_NAME} (or
     * {@link CommonComponents#EMPTY}). Returning a fresh copy guarantees that callers which cast
     * {@code stack.getHoverName()} / {@code item.getName(stack)} to {@link MutableComponent} and
     * call {@code append()} or {@code withStyle()} can never mutate {@code DataComponents.ITEM_NAME}
     * in-place across the client.
     */
    public static Component resolveAndCopyMutable(Item item, Component original) {
        Component resolved = resolve(item, original);
        if (resolved != original) {
            return resolved;
        }
        return copyIfMutable(original);
    }

    /**
     * Resolves missing translation keys for {@code ItemStack.getItemName()} and defensively copies
     * {@code original} if a modded {@link Item#getName(net.minecraft.world.item.ItemStack)} override
     * bypassed {@code super.getName(stack)} and returned the shared {@code DataComponents.ITEM_NAME}
     * instance (or {@link CommonComponents#EMPTY}) directly. Avoids double-copying when
     * {@code Item.getName(ItemStack)} already returned a fresh copy.
     */
    public static Component resolveForItemStack(Item item, Component original, Component storedItemName) {
        Component resolved = resolve(item, original);
        if (resolved != original) {
            return resolved;
        }
        if (original instanceof MutableComponent && (original == storedItemName || original == CommonComponents.EMPTY)) {
            return original.copy();
        }
        return original;
    }

    public static Component copyIfMutable(Component component) {
        if (component instanceof MutableComponent mutable) {
            return mutable.copy();
        }
        return component;
    }

    static Component resolveWithLanguage(Item item, Component original, TranslatableContents tc, Language lang) {
        String key = tc.getKey();
        if (lang.has(key)) {
            return original;
        }

        Object[] args = tc.getArgs();
        boolean noArgs = args == null || args.length == 0;
        LangCache cache = cacheFor(lang);

        // Cache only the immutable ResolvedTarget (never a shared MutableComponent) so every caller
        // receives a fresh MutableComponent safe to mutate via withStyle()/append() across threads.
        ResolvedTarget target;
        if (item instanceof BlockItem) {
            BlockItemTargetEntry cached = cache.targetByBlockItem.get(item);
            if (cached != null && cached.sourceKey().equals(key)) {
                target = cached.target();
            } else {
                target = computeTarget(item, key, true, lang);
                if (cache.targetByBlockItem.size() < MAX_CACHE_ENTRIES) {
                    cache.targetByBlockItem.put(item, new BlockItemTargetEntry(key, target));
                }
            }
        } else {
            target = cache.targetByKey.get(key);
            if (target == null) {
                target = computeTarget(null, key, true, lang);
                if (cache.targetByKey.size() < MAX_CACHE_ENTRIES) {
                    cache.targetByKey.putIfAbsent(key, target);
                }
            }
        }
        if (target == ResolvedTarget.NONE || (!noArgs && target.fallback() != null)) {
            return original;
        }
        Object[] effectiveArgs = target.overrideArgs() != null ? target.overrideArgs() : args;
        return rebuild(target.key(), target.fallback(), effectiveArgs, original);
    }

    private static ResolvedTarget computeTarget(Item item, String key, boolean allowHumanize, Language lang) {
        if (item instanceof BlockItem blockItem) {
            Block block = blockItem.getBlock();
            if (block != null) {
                String blockKey = block.getDescriptionId();
                if (blockKey != null && !blockKey.equals(key) && lang.has(blockKey)) {
                    return new ResolvedTarget(blockKey, null, null);
                }
                try {
                    Component blockName = block.getName();
                    if (blockName != null && blockName.getContents() instanceof TranslatableContents btc) {
                        String altKey = btc.getKey();
                        if (altKey != null && !altKey.equals(key) && lang.has(altKey)) {
                            return new ResolvedTarget(altKey, null, btc.getArgs());
                        }
                    }
                } catch (RuntimeException ignored) {
                    // Some modded blocks may throw outside a full world context; fall through safely.
                }
            }
        }

        if (key.startsWith(ITEM_PREFIX)) {
            String altBlockKey = BLOCK_PREFIX + key.substring(ITEM_PREFIX.length());
            if (lang.has(altBlockKey)) {
                return new ResolvedTarget(altBlockKey, null, null);
            }
        }

        if (allowHumanize) {
            String humanized = humanizeKey(key);
            if (humanized != null) {
                return new ResolvedTarget(key, humanized, null);
            }
        }

        return ResolvedTarget.NONE;
    }

    static String humanizeKey(String key) {
        int firstDot = key.indexOf('.');
        if (firstDot < 0) {
            return null;
        }
        int secondDot = key.indexOf('.', firstDot + 1);
        if (secondDot < 0 || secondDot + 1 >= key.length()) {
            return null;
        }
        String ns = key.substring(firstDot + 1, secondDot);
        String path = key.substring(secondDot + 1);
        if (!ns.isEmpty() && path.startsWith(ns + ".") && path.length() > ns.length() + 1) {
            path = path.substring(ns.length() + 1);
        }
        StringBuilder sb = new StringBuilder(path.length());
        boolean capNext = true;
        for (int i = 0; i < path.length(); i++) {
            char c = path.charAt(i);
            if (c == '_' || c == '.' || c == '/') {
                if (!sb.isEmpty() && sb.charAt(sb.length() - 1) != ' ') {
                    sb.append(' ');
                }
                capNext = true;
            } else {
                sb.append(capNext ? Character.toUpperCase(c) : c);
                capNext = false;
            }
        }
        while (!sb.isEmpty() && sb.charAt(sb.length() - 1) == ' ') {
            sb.setLength(sb.length() - 1);
        }
        return sb.isEmpty() ? null : sb.toString();
    }

    private static MutableComponent rebuild(String key, String fallback, Object[] args, Component original) {
        MutableComponent out;
        if (fallback != null) {
            out = Component.translatableWithFallback(key, fallback);
        } else if (args != null && args.length > 0) {
            out = Component.translatable(key, args);
        } else {
            out = Component.translatable(key);
        }
        out.setStyle(original.getStyle());
        for (Component sibling : original.getSiblings()) {
            out.append(sibling.copy());
        }
        return out;
    }
}
