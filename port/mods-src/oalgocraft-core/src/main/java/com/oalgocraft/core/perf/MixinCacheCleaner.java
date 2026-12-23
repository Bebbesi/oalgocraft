package com.oalgocraft.core.perf;

import com.oalgocraft.core.OalgoCraft;
import java.lang.reflect.Field;
import java.util.Collection;
import java.util.Iterator;
import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Post-boot pruning of SpongePowered Mixin's static {@code ClassInfo.cache}.
 *
 * <p>During mod discovery and early classloading across 200+ JARs, Mixin parses ASM metadata for
 * tens of thousands of non-mixin classes (library classes, superclasses, interfaces) and retains
 * them indefinitely in {@code org.spongepowered.asm.mixin.transformer.ClassInfo.cache}.
 *
 * <p>Pruning entries after {@code FMLLoadCompleteEvent} while strictly preserving
 * {@code java/lang/Object}, mixin classes, and any class with registered/applied mixins matches
 * ModernFix's proven {@code clear_mixin_classinfo} strategy: late-loaded classes still re-populate
 * their {@code ClassInfo} lazily on demand from MixinService's bytecode provider, while tens of
 * megabytes of dead boot-time metadata are released to GC on both client and dedicated server.
 */
public final class MixinCacheCleaner {
    private static final String CLASS_INFO_NAME = "org.spongepowered.asm.mixin.transformer.ClassInfo";
    private static final String OBJECT_KEY = "java/lang/Object";
    private static final AtomicBoolean RAN = new AtomicBoolean(false);

    private MixinCacheCleaner() {}

    public static void pruneOnceAfterLoadComplete() {
        if (!OalgoPerfFlags.MIXIN_CACHE_CLEANUP) {
            return;
        }
        if (!RAN.compareAndSet(false, true)) {
            return;
        }
        try {
            Class<?> classInfoClass = Class.forName(CLASS_INFO_NAME, false, MixinCacheCleaner.class.getClassLoader());
            PruneResult result = pruneClassInfoCacheReflective(classInfoClass);
            OalgoCraft.LOG.info(
                    "[oalgocraft-perf] Pruned Mixin ClassInfo.cache: removed={} kept={} (before={})",
                    result.removed(),
                    result.kept(),
                    result.before());
        } catch (Throwable t) {
            OalgoCraft.LOG.debug("[oalgocraft-perf] Skipping Mixin ClassInfo.cache cleanup: {}", t.toString());
        }
    }

    static PruneResult pruneClassInfoCacheReflective(Class<?> classInfoClass) throws Exception {
        Field cacheField = classInfoClass.getDeclaredField("cache");
        cacheField.setAccessible(true);
        @SuppressWarnings("unchecked")
        Map<String, Object> cache = (Map<String, Object>) cacheField.get(null);
        if (cache == null) {
            return new PruneResult(0, 0, 0);
        }

        Object objectSentinel = readOptionalStaticField(classInfoClass, "OBJECT");
        Field isMixinField = findOptionalField(classInfoClass, "isMixin");
        Field mixinsField = findOptionalField(classInfoClass, "mixins");
        Field appliedMixinsField = findOptionalField(classInfoClass, "appliedMixins");

        return pruneMap(cache, objectSentinel, entry -> shouldKeepEntry(
                entry, objectSentinel, isMixinField, mixinsField, appliedMixinsField));
    }

    @FunctionalInterface
    interface KeepPredicate {
        boolean keep(Object classInfo);
    }

    static PruneResult pruneMap(Map<String, Object> cache, Object objectSentinel, KeepPredicate keepPredicate) {
        if (cache == null) {
            return new PruneResult(0, 0, 0);
        }
        int before;
        int removed = 0;
        int kept = 0;
        synchronized (cache) {
            before = cache.size();
            Iterator<Map.Entry<String, Object>> it = cache.entrySet().iterator();
            while (it.hasNext()) {
                Map.Entry<String, Object> entry = it.next();
                String key = entry.getKey();
                Object val = entry.getValue();
                if (OBJECT_KEY.equals(key) || (objectSentinel != null && val == objectSentinel)) {
                    kept++;
                    continue;
                }
                if (val != null && keepPredicate.keep(val)) {
                    kept++;
                    continue;
                }
                it.remove();
                removed++;
            }
        }
        return new PruneResult(before, removed, kept);
    }

    private static boolean shouldKeepEntry(
            Object ci,
            Object objectSentinel,
            Field isMixinField,
            Field mixinsField,
            Field appliedMixinsField) {
        if (ci == null || ci == objectSentinel) {
            return true;
        }
        try {
            if (isMixinField != null && isMixinField.getBoolean(ci)) {
                return true;
            }
            if (mixinsField != null) {
                Object mixins = mixinsField.get(ci);
                if (mixins instanceof Collection<?> c && !c.isEmpty()) {
                    return true;
                }
            }
            if (appliedMixinsField != null) {
                Object applied = appliedMixinsField.get(ci);
                if (applied instanceof Collection<?> c && !c.isEmpty()) {
                    return true;
                }
            }
            return false;
        } catch (Throwable ignored) {
            // If inspection fails for any entry, preserve it defensively.
            return true;
        }
    }

    private static Field findOptionalField(Class<?> clazz, String name) {
        try {
            Field f = clazz.getDeclaredField(name);
            f.setAccessible(true);
            return f;
        } catch (ReflectiveOperationException ignored) {
            return null;
        }
    }

    private static Object readOptionalStaticField(Class<?> clazz, String name) {
        Field f = findOptionalField(clazz, name);
        if (f == null) {
            return null;
        }
        try {
            return f.get(null);
        } catch (ReflectiveOperationException ignored) {
            return null;
        }
    }

    public record PruneResult(int before, int removed, int kept) {}
}
