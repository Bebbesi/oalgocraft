package com.latexcraft.v3.weapon.tactical;

import java.util.Arrays;
import java.util.List;
import net.minecraft.ChatFormatting;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.level.levelgen.structure.Structure;

/**
 * Complete catalog of all 15 Wave 2 Latex Dimension destinations tracked by the Omega Boss
 * Locator Compass ({@code latexcraft:v3_omega_boss_locator_compass}):
 * <ul>
 *   <li>All 6 Wave 2 Boss Mega-Arenas</li>
 *   <li>All 3 Colossal Fanatic Cathedrals</li>
 *   <li>All 6 Underground Dungeons</li>
 * </ul>
 *
 * <p>Uses exclusive translation keys under {@code compass.latexcraft.v3_omega_target.*} so there
 * can never be a translation-key collision with structure-builder fragments.
 */
public enum OmegaBossTarget {

    // --- 6 Wave 2 Boss Mega-Arenas ---
    CALDERA_CRUCIBLE(
            "v3_boss_arena_caldera_crucible",
            Category.BOSS_ARENA,
            "Caldera Crucible (Obsidian Leviathan)",
            ChatFormatting.DARK_RED,
            0xE04828
    ),
    FANATIC_BASILICA(
            "v3_boss_arena_fanatic_basilica",
            Category.BOSS_ARENA,
            "Fanatic Basilica (Arch-Inquisitor)",
            ChatFormatting.RED,
            0xD6285A
    ),
    ABYSSAL_MAW(
            "v3_boss_arena_abyssal_maw",
            Category.BOSS_ARENA,
            "Abyssal Maw (Abyssal Kraken Empress)",
            ChatFormatting.AQUA,
            0x28D4E0
    ),
    TITAN_FOUNDRY(
            "v3_boss_arena_titan_foundry",
            Category.BOSS_ARENA,
            "Titan Foundry (Ferro Juggernaut)",
            ChatFormatting.GOLD,
            0xE0A030
    ),
    PRISMATIC_SANCTUM(
            "v3_boss_arena_prismatic_sanctum",
            Category.BOSS_ARENA,
            "Prismatic Sanctum (Prismatic Seraph)",
            ChatFormatting.LIGHT_PURPLE,
            0xD058F0
    ),
    BROOD_NEXUS(
            "v3_boss_arena_brood_nexus",
            Category.BOSS_ARENA,
            "Brood Nexus (Primordial Goomother)",
            ChatFormatting.DARK_PURPLE,
            0x9838E8
    ),

    // --- 3 Colossal Fanatic Cathedrals ---
    GRAND_BASILICA(
            "v3_str_col_cathedral_grand_basilica",
            Category.FANATIC_CATHEDRAL,
            "Grand Basilica of the Black Sheen",
            ChatFormatting.DARK_PURPLE,
            0xA83CF0
    ),
    CRIMSON_ABBEY(
            "v3_str_col_cathedral_crimson_abbey",
            Category.FANATIC_CATHEDRAL,
            "Crimson Abbey of Vulcanization",
            ChatFormatting.RED,
            0xD83848
    ),
    OBSIDIAN_PANTHEON(
            "v3_str_col_cathedral_obsidian_pantheon",
            Category.FANATIC_CATHEDRAL,
            "Obsidian Pantheon of the Zealots",
            ChatFormatting.GOLD,
            0xC89638
    ),

    // --- 6 Underground Dungeons ---
    FANATIC_CATACOMBS(
            "v3_str_dung_fanatic_catacombs",
            Category.UNDERGROUND_DUNGEON,
            "Fanatic Catacombs",
            ChatFormatting.DARK_RED,
            0xB8384C
    ),
    FLOODED_BIOLUM_VAULT(
            "v3_str_dung_flooded_biolum_vault",
            Category.UNDERGROUND_DUNGEON,
            "Flooded Bioluminescent Vault",
            ChatFormatting.DARK_AQUA,
            0x2AD0D8
    ),
    MOLTEN_CRUCIBLE_MINES(
            "v3_str_dung_molten_crucible_mines",
            Category.UNDERGROUND_DUNGEON,
            "Molten Crucible Mines",
            ChatFormatting.GOLD,
            0xE07428
    ),
    ABYSSAL_GEODE_PRISON(
            "v3_str_dung_abyssal_geode_prison",
            Category.UNDERGROUND_DUNGEON,
            "Abyssal Geode Prison",
            ChatFormatting.LIGHT_PURPLE,
            0xC054E8
    ),
    CONTAINMENT_SUBLEVEL9(
            "v3_str_dung_containment_sublevel9",
            Category.UNDERGROUND_DUNGEON,
            "Containment Sublevel 9",
            ChatFormatting.GRAY,
            0x62C8DC
    ),
    DEEP_ELASTOMER_RELIQUARY(
            "v3_str_dung_deep_elastomer_reliquary",
            Category.UNDERGROUND_DUNGEON,
            "Deep Elastomer Reliquary",
            ChatFormatting.DARK_PURPLE,
            0xB048E6
    );

    public enum Category {
        BOSS_ARENA("boss_arena", "Boss Mega-Arena", ChatFormatting.GOLD),
        FANATIC_CATHEDRAL("cathedral", "Fanatic Cathedral", ChatFormatting.LIGHT_PURPLE),
        UNDERGROUND_DUNGEON("dungeon", "Underground Dungeon", ChatFormatting.AQUA);

        private final String slug;
        private final String fallbackEn;
        private final ChatFormatting color;

        Category(String slug, String fallbackEn, ChatFormatting color) {
            this.slug = slug;
            this.fallbackEn = fallbackEn;
            this.color = color;
        }

        public String slug() {
            return slug;
        }

        public String langKey() {
            return "compass.latexcraft.v3_omega_category." + slug;
        }

        public String fallbackEn() {
            return fallbackEn;
        }

        public ChatFormatting color() {
            return color;
        }
    }

    private final String structureId;
    private final Category category;
    private final ResourceKey<Structure> structureKey;
    private final String fallbackEn;
    private final ChatFormatting accentColor;
    private final int beamColorRgb;

    OmegaBossTarget(
            String structureId,
            Category category,
            String fallbackEn,
            ChatFormatting accentColor,
            int beamColorRgb
    ) {
        this.structureId = structureId;
        this.category = category;
        this.structureKey = ResourceKey.create(Registries.STRUCTURE, TacticalGearIds.id(structureId));
        this.fallbackEn = fallbackEn;
        this.accentColor = accentColor;
        this.beamColorRgb = beamColorRgb;
    }

    public String structureId() {
        return structureId;
    }

    public Category category() {
        return category;
    }

    public ResourceKey<Structure> structureKey() {
        return structureKey;
    }

    public String nameKey() {
        return "compass.latexcraft.v3_omega_target." + structureId;
    }

    public String fallbackEn() {
        return fallbackEn;
    }

    public ChatFormatting accentColor() {
        return accentColor;
    }

    public int beamColorRgb() {
        return beamColorRgb;
    }

    public static OmegaBossTarget byIndex(int index) {
        OmegaBossTarget[] all = values();
        return all[TacticalGearMath.normalizeIndex(index, all.length)];
    }

    public static List<OmegaBossTarget> byCategory(Category category) {
        return Arrays.stream(values()).filter(t -> t.category == category).toList();
    }
}
