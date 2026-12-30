package com.latexcraft.v2.relic;

import com.latexcraft.v2.ModIdsV2;
import java.util.List;
import java.util.Objects;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.JukeboxSong;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Standalone Wave v1.0.65 registry and integration contract for the 4 collectible playable
 * MC 26.4 Latex Dimension Music Discs:
 *
 * <ul>
 *   <li>{@code latexcraft:music_disc_velvet_twilight} (song {@code latexcraft:velvet_twilight}, 51.2s, comparator 12)</li>
 *   <li>{@code latexcraft:music_disc_abyssal_depths} (song {@code latexcraft:abyssal_depths}, 54.0s, comparator 13)</li>
 *   <li>{@code latexcraft:music_disc_obsidian_citadel} (song {@code latexcraft:obsidian_citadel}, 52.0s, comparator 14)</li>
 *   <li>{@code latexcraft:music_disc_boss_sovereigns} (song {@code latexcraft:boss_sovereigns}, 48.0s, comparator 15)</li>
 * </ul>
 *
 * <p>100% dedicated-server safe (zero client references): invoke
 * {@link #register(DeferredRegister.Items)} during mod bootstrap.
 */
public final class ModMusicDiscsV7 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String MUSIC_DISC_VELVET_TWILIGHT_ID = "music_disc_velvet_twilight";
    public static final String MUSIC_DISC_ABYSSAL_DEPTHS_ID = "music_disc_abyssal_depths";
    public static final String MUSIC_DISC_OBSIDIAN_CITADEL_ID = "music_disc_obsidian_citadel";
    public static final String MUSIC_DISC_BOSS_SOVEREIGNS_ID = "music_disc_boss_sovereigns";

    public static final ResourceKey<JukeboxSong> SONG_VELVET_TWILIGHT = songKey("velvet_twilight");
    public static final ResourceKey<JukeboxSong> SONG_ABYSSAL_DEPTHS = songKey("abyssal_depths");
    public static final ResourceKey<JukeboxSong> SONG_OBSIDIAN_CITADEL = songKey("obsidian_citadel");
    public static final ResourceKey<JukeboxSong> SONG_BOSS_SOVEREIGNS = songKey("boss_sovereigns");

    /** Pure metadata contract for each playable Latex Dimension music disc. */
    public record MusicDiscSpec(
            String itemId,
            String songId,
            ResourceKey<JukeboxSong> songKey,
            String soundEventId,
            float lengthInSeconds,
            int comparatorOutput,
            Rarity rarity,
            ChatFormatting loreColor,
            String fallbackLore
    ) {
        public String loreKey() {
            return "tooltip.latexcraft." + itemId + ".lore";
        }

        public String descriptionKey() {
            return "jukebox_song.latexcraft." + songId;
        }
    }

    public static final MusicDiscSpec VELVET_TWILIGHT_SPEC = new MusicDiscSpec(
            MUSIC_DISC_VELVET_TWILIGHT_ID,
            "velvet_twilight",
            SONG_VELVET_TWILIGHT,
            "music_velvet_twilight",
            51.2F,
            12,
            Rarity.RARE,
            ChatFormatting.LIGHT_PURPLE,
            "Warm rose-gold twilight harmonies of the Velvet Forest."
    );

    public static final MusicDiscSpec ABYSSAL_DEPTHS_SPEC = new MusicDiscSpec(
            MUSIC_DISC_ABYSSAL_DEPTHS_ID,
            "abyssal_depths",
            SONG_ABYSSAL_DEPTHS,
            "music_abyssal_depths",
            54.0F,
            13,
            Rarity.RARE,
            ChatFormatting.AQUA,
            "Aquatic crystal resonance pressed into dark abyssal vinyl."
    );

    public static final MusicDiscSpec OBSIDIAN_CITADEL_SPEC = new MusicDiscSpec(
            MUSIC_DISC_OBSIDIAN_CITADEL_ID,
            "obsidian_citadel",
            SONG_OBSIDIAN_CITADEL,
            "music_obsidian_citadel",
            52.0F,
            14,
            Rarity.RARE,
            ChatFormatting.DARK_PURPLE,
            "Gothic-industrial echoes from the containment spires."
    );

    public static final MusicDiscSpec BOSS_SOVEREIGNS_SPEC = new MusicDiscSpec(
            MUSIC_DISC_BOSS_SOVEREIGNS_ID,
            "boss_sovereigns",
            SONG_BOSS_SOVEREIGNS,
            "music_boss_sovereigns",
            48.0F,
            15,
            Rarity.EPIC,
            ChatFormatting.GOLD,
            "Rhythmic sovereign anthem etched onto gilded obsidian."
    );

    public static final List<MusicDiscSpec> ALL_SPECS = List.of(
            VELVET_TWILIGHT_SPEC,
            ABYSSAL_DEPTHS_SPEC,
            OBSIDIAN_CITADEL_SPEC,
            BOSS_SOVEREIGNS_SPEC
    );

    /** Canonical ordered list of all 4 playable Latex Dimension music disc item IDs. */
    public static final List<String> REGISTERED_ITEM_IDS = List.of(
            MUSIC_DISC_VELVET_TWILIGHT_ID,
            MUSIC_DISC_ABYSSAL_DEPTHS_ID,
            MUSIC_DISC_OBSIDIAN_CITADEL_ID,
            MUSIC_DISC_BOSS_SOVEREIGNS_ID
    );

    /** Convenience alias matching {@link #REGISTERED_ITEM_IDS}. */
    public static final List<String> ALL_ITEM_IDS = REGISTERED_ITEM_IDS;

    private static volatile RegisteredMusicDiscs registered;

    private ModMusicDiscsV7() {}

    /**
     * Registers all 4 playable MC 26.4 music discs into the caller-supplied
     * {@link DeferredRegister.Items} using {@link Item.Properties#jukeboxPlayable(ResourceKey)}.
     */
    public static RegisteredMusicDiscs register(DeferredRegister.Items items) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");
        DeferredItem<LatexMusicDiscItem> velvet = registerDisc(items, VELVET_TWILIGHT_SPEC);
        DeferredItem<LatexMusicDiscItem> abyssal = registerDisc(items, ABYSSAL_DEPTHS_SPEC);
        DeferredItem<LatexMusicDiscItem> citadel = registerDisc(items, OBSIDIAN_CITADEL_SPEC);
        DeferredItem<LatexMusicDiscItem> bosses = registerDisc(items, BOSS_SOVEREIGNS_SPEC);

        RegisteredMusicDiscs result = new RegisteredMusicDiscs(velvet, abyssal, citadel, bosses);
        registered = result;
        return result;
    }

    /** Returns the most recently registered music disc holders, or {@code null} if not yet wired. */
    public static RegisteredMusicDiscs getRegistered() {
        return registered;
    }

    private static DeferredItem<LatexMusicDiscItem> registerDisc(
            DeferredRegister.Items items,
            MusicDiscSpec spec
    ) {
        return items.registerItem(
                spec.itemId(),
                props -> new LatexMusicDiscItem(spec, props),
                props -> props
                        .stacksTo(1)
                        .rarity(spec.rarity())
                        .fireResistant()
                        .jukeboxPlayable(spec.songKey())
        );
    }

    private static ResourceKey<JukeboxSong> songKey(String songPath) {
        return ResourceKey.create(Registries.JUKEBOX_SONG, ModIdsV2.id(songPath));
    }

    /** Holder bundle returned by {@link #register(DeferredRegister.Items)}. */
    public record RegisteredMusicDiscs(
            DeferredItem<LatexMusicDiscItem> velvetTwilight,
            DeferredItem<LatexMusicDiscItem> abyssalDepths,
            DeferredItem<LatexMusicDiscItem> obsidianCitadel,
            DeferredItem<LatexMusicDiscItem> bossSovereigns
    ) {
        public List<DeferredItem<LatexMusicDiscItem>> asList() {
            return List.of(velvetTwilight, abyssalDepths, obsidianCitadel, bossSovereigns);
        }
    }

    /**
     * Playable MC 26.4 jukebox music disc item carrying thematic bilingual lore alongside the
     * native {@link net.minecraft.core.component.DataComponents#JUKEBOX_PLAYABLE} song header.
     */
    public static class LatexMusicDiscItem extends Item {
        private final MusicDiscSpec spec;

        public LatexMusicDiscItem(MusicDiscSpec spec, Item.Properties properties) {
            super(properties);
            this.spec = Objects.requireNonNull(spec, "spec must not be null");
        }

        public MusicDiscSpec getSpec() {
            return spec;
        }

        @Override
        @SuppressWarnings("deprecation")
        public void appendHoverText(
                ItemStack stack,
                TooltipContext context,
                TooltipDisplay tooltipDisplay,
                Consumer<Component> tooltipAdder,
                TooltipFlag flag
        ) {
            super.appendHoverText(stack, context, tooltipDisplay, tooltipAdder, flag);
            tooltipAdder.accept(Component.translatableWithFallback(
                    spec.loreKey(),
                    spec.fallbackLore()
            ).withStyle(spec.loreColor(), ChatFormatting.ITALIC));
        }
    }
}
