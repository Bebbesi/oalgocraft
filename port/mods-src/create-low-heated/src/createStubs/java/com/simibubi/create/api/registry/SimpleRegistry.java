package com.simibubi.create.api.registry;

public interface SimpleRegistry<K, V> {
    void register(K key, V value);
}
