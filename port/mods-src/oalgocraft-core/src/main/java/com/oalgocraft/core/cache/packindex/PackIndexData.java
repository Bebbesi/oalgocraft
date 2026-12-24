package com.oalgocraft.core.cache.packindex;

import java.util.Map;
import java.util.Objects;
import java.util.Set;

/**
 * Pure data carrier for a cached archive pack index: valid namespaces and their
 * lexicographically sorted relative resource paths.
 */
public record PackIndexData(
        Set<String> namespaces,
        Map<String, String[]> entriesByNamespace
) {
    public static final PackIndexData EMPTY = new PackIndexData(Set.of(), Map.of());

    public PackIndexData {
        Objects.requireNonNull(namespaces, "namespaces");
        Objects.requireNonNull(entriesByNamespace, "entriesByNamespace");
    }
}
