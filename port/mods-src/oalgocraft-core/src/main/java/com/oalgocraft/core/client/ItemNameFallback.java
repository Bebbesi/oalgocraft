package com.oalgocraft.core.client;

import net.minecraft.locale.Language;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.MutableComponent;
import net.minecraft.network.chat.contents.TranslatableContents;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.level.block.Block;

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

    private ItemNameFallback() {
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

    static Component resolveWithLanguage(Item item, Component original, TranslatableContents tc, Language lang) {
        String key = tc.getKey();
        if (lang.has(key)) {
            return original;
        }

        Object[] args = tc.getArgs();

        if (item instanceof BlockItem blockItem) {
            Block block = blockItem.getBlock();
            if (block != null) {
                String blockKey = block.getDescriptionId();
                if (blockKey != null && !blockKey.equals(key) && lang.has(blockKey)) {
                    return rebuild(blockKey, null, args, original);
                }
                try {
                    Component blockName = block.getName();
                    if (blockName != null && blockName.getContents() instanceof TranslatableContents btc) {
                        String altKey = btc.getKey();
                        if (altKey != null && !altKey.equals(key) && lang.has(altKey)) {
                            return rebuild(altKey, null, btc.getArgs(), original);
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
                return rebuild(altBlockKey, null, args, original);
            }
        }

        if (args == null || args.length == 0) {
            String humanized = humanizeKey(key);
            if (humanized != null) {
                return rebuild(key, humanized, null, original);
            }
        }

        return original;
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
