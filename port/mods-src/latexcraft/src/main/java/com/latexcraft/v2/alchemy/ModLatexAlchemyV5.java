package com.latexcraft.v2.alchemy;

import com.latexcraft.v2.ModIdsV2;
import java.util.List;
import java.util.Objects;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.jetbrains.annotations.Nullable;

/**
 * Standalone Wave v1.0.63 registry for all 6 Craftable Dimension Elixirs &amp; Delicacies.
 *
 * <p>Kept strictly standalone and dedicated-server safe (zero client rendering references):
 * invoke {@link #register(DeferredRegister.Items)} during mod initialization without modifying
 * shared v1/v2 registry classes.
 *
 * <ol>
 *   <li>{@code latexcraft:elixir_velvet_swiftness} — Speed II + Jump Boost II (3:00)</li>
 *   <li>{@code latexcraft:elixir_abyssal_depths} — Water Breathing + Night Vision (4:00)</li>
 *   <li>{@code latexcraft:elixir_obsidian_aegis} — Resistance II + Absorption II (2:00)</li>
 *   <li>{@code latexcraft:elixir_seraph_levitation} — Slow Falling + Regeneration II (2:00)</li>
 *   <li>{@code latexcraft:candied_resin_amber} — Fast-eat snack (+6 nutrition, 0.8 sat, Haste I 60s)</li>
 *   <li>{@code latexcraft:luminous_lotus_tea} — Cures negative goo/slowness/poison + heals 6 HP</li>
 * </ol>
 */
public final class ModLatexAlchemyV5 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String ELIXIR_VELVET_SWIFTNESS_ID = "elixir_velvet_swiftness";
    public static final String ELIXIR_ABYSSAL_DEPTHS_ID = "elixir_abyssal_depths";
    public static final String ELIXIR_OBSIDIAN_AEGIS_ID = "elixir_obsidian_aegis";
    public static final String ELIXIR_SERAPH_LEVITATION_ID = "elixir_seraph_levitation";
    public static final String CANDIED_RESIN_AMBER_ID = "candied_resin_amber";
    public static final String LUMINOUS_LOTUS_TEA_ID = "luminous_lotus_tea";

    /** Canonical ordered list of all 6 Wave v1.0.63 Latex Alchemy consumable item IDs. */
    public static final List<String> REGISTERED_ITEM_IDS = List.of(
            ELIXIR_VELVET_SWIFTNESS_ID,
            ELIXIR_ABYSSAL_DEPTHS_ID,
            ELIXIR_OBSIDIAN_AEGIS_ID,
            ELIXIR_SERAPH_LEVITATION_ID,
            CANDIED_RESIN_AMBER_ID,
            LUMINOUS_LOTUS_TEA_ID
    );

    public static final List<String> ALL_ITEM_IDS = REGISTERED_ITEM_IDS;

    private static volatile RegisteredLatexAlchemy registered;

    private ModLatexAlchemyV5() {}

    /**
     * Registers all 6 Dimension Elixirs &amp; Delicacies into the caller-supplied NeoForge
     * {@link DeferredRegister.Items} and caches the resulting holder bundle.
     */
    public static RegisteredLatexAlchemy register(DeferredRegister.Items items) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredItem<LatexAlchemyItem> velvetSwiftness =
                registerConsumable(items, LatexAlchemyType.ELIXIR_VELVET_SWIFTNESS);
        DeferredItem<LatexAlchemyItem> abyssalDepths =
                registerConsumable(items, LatexAlchemyType.ELIXIR_ABYSSAL_DEPTHS);
        DeferredItem<LatexAlchemyItem> obsidianAegis =
                registerConsumable(items, LatexAlchemyType.ELIXIR_OBSIDIAN_AEGIS);
        DeferredItem<LatexAlchemyItem> seraphLevitation =
                registerConsumable(items, LatexAlchemyType.ELIXIR_SERAPH_LEVITATION);
        DeferredItem<LatexAlchemyItem> candiedResinAmber =
                registerConsumable(items, LatexAlchemyType.CANDIED_RESIN_AMBER);
        DeferredItem<LatexAlchemyItem> luminousLotusTea =
                registerConsumable(items, LatexAlchemyType.LUMINOUS_LOTUS_TEA);

        RegisteredLatexAlchemy result = new RegisteredLatexAlchemy(
                velvetSwiftness,
                abyssalDepths,
                obsidianAegis,
                seraphLevitation,
                candiedResinAmber,
                luminousLotusTea
        );
        registered = result;
        return result;
    }

    public static @Nullable RegisteredLatexAlchemy getRegistered() {
        return registered;
    }

    private static DeferredItem<LatexAlchemyItem> registerConsumable(
            DeferredRegister.Items items,
            LatexAlchemyType type
    ) {
        return items.registerItem(
                type.itemId(),
                props -> new LatexAlchemyItem(LatexAlchemyItem.applyProperties(props, type), type)
        );
    }

    /** Holder bundle returned by {@link #register(DeferredRegister.Items)}. */
    public record RegisteredLatexAlchemy(
            DeferredItem<LatexAlchemyItem> elixirVelvetSwiftness,
            DeferredItem<LatexAlchemyItem> elixirAbyssalDepths,
            DeferredItem<LatexAlchemyItem> elixirObsidianAegis,
            DeferredItem<LatexAlchemyItem> elixirSeraphLevitation,
            DeferredItem<LatexAlchemyItem> candiedResinAmber,
            DeferredItem<LatexAlchemyItem> luminousLotusTea
    ) {
        public List<DeferredItem<LatexAlchemyItem>> itemsAsList() {
            return List.of(
                    elixirVelvetSwiftness,
                    elixirAbyssalDepths,
                    elixirObsidianAegis,
                    elixirSeraphLevitation,
                    candiedResinAmber,
                    luminousLotusTea
            );
        }
    }
}
