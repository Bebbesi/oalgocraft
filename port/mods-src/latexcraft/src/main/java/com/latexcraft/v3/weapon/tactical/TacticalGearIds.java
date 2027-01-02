package com.latexcraft.v3.weapon.tactical;

import com.latexcraft.ModIds;
import java.util.List;
import java.util.regex.Pattern;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.item.Item;

/**
 * Canonical registry paths, keys, and immutable collections for Wave 2 V3 Tactical Shields,
 * Mobility Gear, and the Omega Boss Locator Compass.
 *
 * <p>Kept strictly free of Minecraft static registry bootstrap and client references so JUnit 5
 * tests and dedicated servers can inspect every identifier cleanly.
 */
public final class TacticalGearIds {

    public static final String MOD_ID = ModIds.MOD_ID;

    // 4 Tactical Gear Items
    public static final String FERRO_POLYMER_RIOT_SHIELD = "v3_ferro_polymer_riot_shield";
    public static final String PRISMATIC_BARRIER_AEGIS = "v3_prismatic_barrier_aegis";
    public static final String ELASTOMER_GRAPPLING_HOOK = "v3_elastomer_grappling_hook";
    public static final String OMEGA_BOSS_LOCATOR_COMPASS = "v3_omega_boss_locator_compass";

    // 1 Grappling Tether Projectile / Anchor Entity
    public static final String ELASTOMER_GRAPPLE_HOOK_ENTITY = "v3_elastomer_grapple_hook";

    /** Ordered canonical item IDs registered by {@link ModTacticalGearV3}. */
    public static final List<String> REGISTERED_ITEM_IDS = List.of(
            FERRO_POLYMER_RIOT_SHIELD,
            PRISMATIC_BARRIER_AEGIS,
            ELASTOMER_GRAPPLING_HOOK,
            OMEGA_BOSS_LOCATOR_COMPASS
    );

    /** Shield item IDs with blocking variant models ({@code *_blocking}). */
    public static final List<String> SHIELD_ITEM_IDS = List.of(
            FERRO_POLYMER_RIOT_SHIELD,
            PRISMATIC_BARRIER_AEGIS
    );

    /** Ordered canonical entity IDs registered by {@link ModTacticalGearV3}. */
    public static final List<String> REGISTERED_ENTITY_IDS = List.of(
            ELASTOMER_GRAPPLE_HOOK_ENTITY
    );

    // Anvil repair item keys (Wave 1 V3 minerals with v1 fallback)
    public static final ResourceKey<Item> FERRO_POLYMER_INGOT_KEY =
            ResourceKey.create(Registries.ITEM, ModIds.id("ferro_polymer_ingot"));
    public static final ResourceKey<Item> AETHER_ELASTOMER_INGOT_KEY =
            ResourceKey.create(Registries.ITEM, ModIds.id("aether_elastomer_ingot"));
    public static final ResourceKey<Item> PRISMATIC_AMBER_GEM_KEY =
            ResourceKey.create(Registries.ITEM, ModIds.id("prismatic_amber_gem"));
    public static final ResourceKey<Item> ELASTIUM_INGOT_KEY =
            ResourceKey.create(Registries.ITEM, ModIds.id("elastium_ingot"));
    public static final ResourceKey<Item> RUBBER_STEEL_INGOT_KEY =
            ResourceKey.create(Registries.ITEM, ModIds.id(ModIds.RUBBER_STEEL_INGOT));

    private static final Pattern VALID_PATH = Pattern.compile("^[a-z0-9_]+$");

    private TacticalGearIds() {}

    public static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(MOD_ID, path);
    }

    public static String full(String path) {
        return MOD_ID + ":" + path;
    }

    public static boolean isValidPath(String path) {
        return path != null && VALID_PATH.matcher(path).matches();
    }
}
