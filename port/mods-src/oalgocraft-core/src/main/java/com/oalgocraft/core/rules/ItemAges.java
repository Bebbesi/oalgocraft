package com.oalgocraft.core.rules;

import net.minecraft.core.Holder;
import net.minecraft.core.component.DataComponentType;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.tags.TagKey;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;

import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.IntSupplier;

/**
 * {@link AgeRules} bound to the item registry, with two caches cleared on tag reload: the full resolution per Item
 * (for commands and tooltips) and a flat byte array indexed by the item's registry id for {@link #age(Item)}, which
 * runs for every inventory slot of every player and must not hash or allocate.
 * <p>
 * For component-addressed guide books ({@code modonomicon:modonomicon} carrying {@code modonomicon:book_id}, and
 * {@code patchouli:guide_book} carrying {@code patchouli:book}), {@link #age(ItemStack)} and {@link #resolve(ItemStack)}
 * resolve the book's own identifier instead of the container item's namespace.
 */
public final class ItemAges {
    static final String MODONOMICON_BOOK_ITEM_ID = "modonomicon:modonomicon";
    static final String MODONOMICON_BOOK_COMPONENT_ID = "modonomicon:book_id";
    static final String PATCHOULI_BOOK_ITEM_ID = "patchouli:guide_book";
    static final String PATCHOULI_BOOK_COMPONENT_ID = "patchouli:book";

    private static final AgeRules.Resolution AIR = new AgeRules.Resolution(0, AgeRules.Source.EXEMPT, "minecraft:air");
    private static final byte UNKNOWN = -1;

    private record ComponentBookRefs(
            Item modonomiconItem,
            DataComponentType<?> modonomiconBookId,
            Item patchouliItem,
            DataComponentType<?> patchouliBook,
            boolean anyLoaded
    ) {
    }

    /** Inverted first-matching tag rule index per item registry id (-1 = no tag rule matches). */
    private record TagRuleTable(int registrySize, int[] firstRuleByItemId) {
    }

    private static volatile ComponentBookRefs componentBookRefs;

    private final AgeRules rules;
    private final Map<Item, AgeRules.Resolution> cache = new ConcurrentHashMap<>();
    private final Map<String, AgeRules.Resolution> bookCache = new ConcurrentHashMap<>();
    /** age + 0, or UNKNOWN; byte writes are atomic, so a race only computes the same value twice. */
    private volatile byte[] ageById = new byte[0];
    private volatile TagRuleTable tagRuleTable;

    public ItemAges(AgeRules rules) {
        this.rules = rules;
    }

    public AgeRules rules() {
        return rules;
    }

    public AgeRules.Resolution resolve(Item item) {
        if (item == null || item == Items.AIR) return AIR;
        AgeRules.Resolution r = cache.get(item);
        if (r == null) {
            r = compute(item);
            cache.put(item, r);
        }
        return r;
    }

    public AgeRules.Resolution resolve(ItemStack stack) {
        if (stack == null || stack.isEmpty()) return AIR;
        Item item = stack.getItem();
        String bookId = extractBookId(stack, item);
        if (bookId != null) {
            return bookCache.computeIfAbsent(bookId, rules::resolveBook);
        }
        return resolve(item);
    }

    public int age(Item item) {
        if (item == null || item == Items.AIR) return 0;
        int id = BuiltInRegistries.ITEM.getId(item);
        byte[] table = ageById;
        if (id < 0) return resolve(item).age();
        if (id >= table.length) {
            synchronized (this) {
                table = ageById;
                if (id >= table.length) {
                    byte[] grown = new byte[Math.max(id + 1, BuiltInRegistries.ITEM.size())];
                    java.util.Arrays.fill(grown, UNKNOWN);
                    System.arraycopy(table, 0, grown, 0, table.length);
                    ageById = table = grown;
                }
            }
        }
        byte cached = table[id];
        if (cached != UNKNOWN) return cached;
        int age = resolve(item).age();
        table[id] = (byte) age;
        return age;
    }

    public int age(ItemStack stack) {
        if (stack == null || stack.isEmpty()) return 0;
        Item item = stack.getItem();
        String bookId = extractBookId(stack, item);
        if (bookId != null) {
            return bookCache.computeIfAbsent(bookId, rules::resolveBook).age();
        }
        return age(item);
    }

    /**
     * Visibility key for JEI bucketing: normal items key directly by {@link Item} with zero allocation, while
     * component-addressed Modonomicon/Patchouli guide books key by {@code "<itemId>|<bookId>"} so each mod's guide
     * unlocks independently in JEI at its own Age.
     */
    public static Object visibilityKey(ItemStack stack) {
        if (stack == null || stack.isEmpty()) return Items.AIR;
        Item item = stack.getItem();
        String bookId = extractBookId(stack, item);
        if (bookId != null) {
            return BuiltInRegistries.ITEM.getKey(item) + "|" + bookId;
        }
        return item;
    }

    static boolean isComponentBookItem(String itemId) {
        return MODONOMICON_BOOK_ITEM_ID.equals(itemId) || PATCHOULI_BOOK_ITEM_ID.equals(itemId);
    }

    static int resolveStackAge(AgeRules rules, String itemId, String bookId, IntSupplier baseItemAge) {
        if (bookId != null && !bookId.isBlank() && isComponentBookItem(itemId)) {
            return rules.resolveBook(bookId).age();
        }
        return baseItemAge.getAsInt();
    }

    static Object visibilityKeyFor(Object itemKey, String itemId, String bookId) {
        if (bookId != null && !bookId.isBlank() && isComponentBookItem(itemId)) {
            return itemId + "|" + bookId;
        }
        return itemKey;
    }

    private static ComponentBookRefs resolveComponentBookRefs() {
        ComponentBookRefs refs = componentBookRefs;
        if (refs != null) return refs;
        if (BuiltInRegistries.ITEM.size() == 0) return null;
        Item modonomicon = BuiltInRegistries.ITEM.getOptional(Identifier.parse(MODONOMICON_BOOK_ITEM_ID)).orElse(null);
        if (modonomicon == Items.AIR) modonomicon = null;
        DataComponentType<?> modonomiconBookId = modonomicon != null
                ? BuiltInRegistries.DATA_COMPONENT_TYPE.getOptional(Identifier.parse(MODONOMICON_BOOK_COMPONENT_ID)).orElse(null)
                : null;
        Item patchouli = BuiltInRegistries.ITEM.getOptional(Identifier.parse(PATCHOULI_BOOK_ITEM_ID)).orElse(null);
        if (patchouli == Items.AIR) patchouli = null;
        DataComponentType<?> patchouliBook = patchouli != null
                ? BuiltInRegistries.DATA_COMPONENT_TYPE.getOptional(Identifier.parse(PATCHOULI_BOOK_COMPONENT_ID)).orElse(null)
                : null;
        refs = new ComponentBookRefs(
                modonomicon,
                modonomiconBookId,
                patchouli,
                patchouliBook,
                (modonomicon != null && modonomiconBookId != null) || (patchouli != null && patchouliBook != null));
        componentBookRefs = refs;
        return refs;
    }

    private static String extractBookId(ItemStack stack, Item item) {
        ComponentBookRefs refs = resolveComponentBookRefs();
        if (refs == null || !refs.anyLoaded()) return null;
        if (item == refs.modonomiconItem() && refs.modonomiconBookId() != null) {
            Object val = stack.get(refs.modonomiconBookId());
            if (val != null) {
                String s = val.toString();
                if (!s.isBlank()) return s;
            }
            return null;
        }
        if (item == refs.patchouliItem() && refs.patchouliBook() != null) {
            Object val = stack.get(refs.patchouliBook());
            if (val != null) {
                String s = val.toString();
                if (!s.isBlank()) return s;
            }
            return null;
        }
        return null;
    }

    private AgeRules.Resolution compute(Item item) {
        Identifier key = BuiltInRegistries.ITEM.getKey(item);
        String id = key.toString();
        String ns = key.getNamespace();
        String path = key.getPath();
        if (!rules.usesTags()) {
            return rules.resolveNormalized(id, ns, path, List.of(), null);
        }
        return rules.resolveNormalizedWithTagIndex(id, ns, path, () -> firstMatchingTagRule(item));
    }

    private int firstMatchingTagRule(Item item) {
        int itemId = BuiltInRegistries.ITEM.getId(item);
        if (itemId < 0) {
            return -1;
        }
        TagRuleTable table = getOrBuildTagRuleTable();
        int[] arr = table.firstRuleByItemId();
        return itemId < arr.length ? arr[itemId] : -1;
    }

    private TagRuleTable getOrBuildTagRuleTable() {
        int regSize = BuiltInRegistries.ITEM.size();
        TagRuleTable table = tagRuleTable;
        if (table != null && table.registrySize() == regSize) {
            return table;
        }
        synchronized (this) {
            table = tagRuleTable;
            if (table != null && table.registrySize() == regSize) {
                return table;
            }
            int[] firstMatch = new int[regSize];
            java.util.Arrays.fill(firstMatch, -1);
            int ruleCount = rules.tagRuleCount();
            for (int ruleIdx = 0; ruleIdx < ruleCount; ruleIdx++) {
                Identifier tagId = Identifier.tryParse(rules.tagRuleId(ruleIdx));
                if (tagId == null) {
                    continue;
                }
                TagKey<Item> tagKey = TagKey.create(Registries.ITEM, tagId);
                for (Holder<Item> holder : BuiltInRegistries.ITEM.getTagOrEmpty(tagKey)) {
                    int id = BuiltInRegistries.ITEM.getId(holder.value());
                    if (id >= 0 && id < regSize && firstMatch[id] == -1) {
                        firstMatch[id] = ruleIdx;
                    }
                }
            }
            table = new TagRuleTable(regSize, firstMatch);
            tagRuleTable = table;
            return table;
        }
    }

    public synchronized void clearCache() {
        cache.clear();
        bookCache.clear();
        ageById = new byte[0];
        tagRuleTable = null;
        componentBookRefs = null;
    }
}
