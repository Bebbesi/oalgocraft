package com.latexcraft.v3.weapon.melee;

import com.latexcraft.ModIds;
import java.util.List;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.tags.TagKey;
import net.minecraft.world.item.Item;

/**
 * Canonical registry IDs, tags, and attribute-modifier identifiers for the 5 Wave 2 heavy melee
 * weapons under {@code com.latexcraft.v3.weapon.melee}.
 *
 * <p>Intentionally free of eager registry initialization so pure-Java unit tests can inspect IDs
 * directly without booting Minecraft registries.
 */
public final class MeleeWeaponsV3Ids {

    public static final String MOD_ID = ModIds.MOD_ID;

    public static final String MOLTEN_LATEX_FLAIL = "v3_molten_latex_flail";
    public static final String RUBBER_STEEL_GREATSWORD = "v3_rubber_steel_greatsword";
    public static final String FANATIC_CENSER_SCYTHE = "v3_fanatic_censer_scythe";
    public static final String ELASTIC_SHOCK_HAMMER = "v3_elastic_shock_hammer";
    public static final String PRESSURIZED_LATEX_SAWBLADE = "v3_pressurized_latex_sawblade";

    /** Ordered list of all 5 V3 heavy melee weapon registry paths. */
    public static final List<String> ALL_WEAPON_IDS = List.of(
            MOLTEN_LATEX_FLAIL,
            RUBBER_STEEL_GREATSWORD,
            FANATIC_CENSER_SCYTHE,
            ELASTIC_SHOCK_HAMMER,
            PRESSURIZED_LATEX_SAWBLADE
    );

    /** Custom item tag grouping all 5 V3 heavy melee weapons. */
    public static final TagKey<Item> TAG_V3_MELEE_WEAPONS =
            TagKey.create(Registries.ITEM, id("v3_melee_weapons"));

    // Wave 1 primary repair ingredient ResourceKeys (paired with #latexcraft:repairs_rubber_steel)
    public static final ResourceKey<Item> REPAIR_VULCANITE_INGOT = itemKey("vulcanite_ingot");
    public static final ResourceKey<Item> REPAIR_FERRO_POLYMER_INGOT = itemKey("ferro_polymer_ingot");
    public static final ResourceKey<Item> REPAIR_ABYSSAL_LATEXITE_INGOT = itemKey("abyssal_latexite_ingot");
    public static final ResourceKey<Item> REPAIR_ELASTIUM_INGOT = itemKey("elastium_ingot");
    public static final ResourceKey<Item> REPAIR_CHROME_FERRITE_INGOT = itemKey("chrome_ferrite_ingot");

    // Attribute modifier identifiers
    public static final Identifier FLAIL_KNOCKBACK_ID = id("v3_wpn_melee_flail_knockback");
    public static final Identifier FLAIL_REACH_ID = id("v3_wpn_melee_flail_reach");
    public static final Identifier GREATSWORD_SWEEP_ID = id("v3_wpn_melee_greatsword_sweep");
    public static final Identifier GREATSWORD_KNOCKBACK_ID = id("v3_wpn_melee_greatsword_knockback");
    public static final Identifier GREATSWORD_REACH_ID = id("v3_wpn_melee_greatsword_reach");
    public static final Identifier SCYTHE_REACH_ID = id("v3_wpn_melee_scythe_reach");
    public static final Identifier SCYTHE_SWEEP_ID = id("v3_wpn_melee_scythe_sweep");
    public static final Identifier HAMMER_KNOCKBACK_ID = id("v3_wpn_melee_hammer_knockback");
    public static final Identifier SAWBLADE_OVERDRIVE_SPEED_ID = id("v3_wpn_melee_sawblade_overdrive_speed");

    private MeleeWeaponsV3Ids() {}

    public static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(MOD_ID, path);
    }

    public static ResourceKey<Item> itemKey(String path) {
        return ResourceKey.create(Registries.ITEM, id(path));
    }
}
