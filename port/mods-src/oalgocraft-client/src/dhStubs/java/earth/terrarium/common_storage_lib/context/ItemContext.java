package earth.terrarium.common_storage_lib.context;

import earth.terrarium.common_storage_lib.lookup.ItemLookup;
import org.jspecify.annotations.Nullable;

/** Compile-only stub of a class in Common Storage Lib. */
public interface ItemContext {
    default <T> @Nullable T find(ItemLookup<T, ItemContext> lookup) {
        throw new UnsupportedOperationException();
    }
}
