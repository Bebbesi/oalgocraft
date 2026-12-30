package com.latexcraft.v2.relic;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.relic.ModMusicDiscsV7.LatexMusicDiscItem;
import com.latexcraft.v2.relic.ModMusicDiscsV7.MusicDiscSpec;
import java.util.List;
import java.util.Objects;
import net.minecraft.ChatFormatting;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.item.JukeboxSong;
import net.minecraft.world.item.Rarity;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Standalone Wave {@code v1.0.66} ("The Grand Sovereign Apotheosis") registry and integration
 * contract for the 2 new playable MC 26.4 Latex Dimension Music Discs (completing 6 total
 * original Dimension OSTs &amp; playable discs alongside {@link ModMusicDiscsV7}):
 *
 * <ul>
 *   <li>{@code latexcraft:music_disc_crystal_caverns} (song {@code latexcraft:crystal_caverns},
 *       50.0s, comparator 10, {@link Rarity#RARE})</li>
 *   <li>{@code latexcraft:music_disc_eclipse_pantheon} (song {@code latexcraft:eclipse_pantheon},
 *       52.0s, comparator 11, {@link Rarity#EPIC})</li>
 * </ul>
 *
 * <p>100% dedicated-server safe (zero client references): invoke
 * {@link #register(DeferredRegister.Items)} during mod bootstrap.
 */
public final class ModMusicDiscsV8 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String MUSIC_DISC_CRYSTAL_CAVERNS_ID = "music_disc_crystal_caverns";
    public static final String MUSIC_DISC_ECLIPSE_PANTHEON_ID = "music_disc_eclipse_pantheon";

    public static final ResourceKey<JukeboxSong> SONG_CRYSTAL_CAVERNS = songKey("crystal_caverns");
    public static final ResourceKey<JukeboxSong> SONG_ECLIPSE_PANTHEON = songKey("eclipse_pantheon");

    public static final MusicDiscSpec CRYSTAL_CAVERNS_SPEC = new MusicDiscSpec(
            MUSIC_DISC_CRYSTAL_CAVERNS_ID,
            "crystal_caverns",
            SONG_CRYSTAL_CAVERNS,
            "music_crystal_caverns",
            50.0F,
            10,
            Rarity.RARE,
            ChatFormatting.AQUA,
            "Luminous amethyst chimes echoing through subterranean crystal halls."
    );

    public static final MusicDiscSpec ECLIPSE_PANTHEON_SPEC = new MusicDiscSpec(
            MUSIC_DISC_ECLIPSE_PANTHEON_ID,
            "eclipse_pantheon",
            SONG_ECLIPSE_PANTHEON,
            "music_eclipse_pantheon",
            52.0F,
            11,
            Rarity.EPIC,
            ChatFormatting.GOLD,
            "Grand gothic organ and sovereign brass etched onto eclipsed obsidian."
    );

    public static final List<MusicDiscSpec> ALL_SPECS = List.of(
            CRYSTAL_CAVERNS_SPEC,
            ECLIPSE_PANTHEON_SPEC
    );

    /** Canonical ordered list of both Wave v1.0.66 playable music disc item IDs. */
    public static final List<String> REGISTERED_ITEM_IDS = List.of(
            MUSIC_DISC_CRYSTAL_CAVERNS_ID,
            MUSIC_DISC_ECLIPSE_PANTHEON_ID
    );

    /** Convenience alias matching {@link #REGISTERED_ITEM_IDS}. */
    public static final List<String> ALL_ITEM_IDS = REGISTERED_ITEM_IDS;

    private static volatile RegisteredMusicDiscsV8 registered;

    private ModMusicDiscsV8() {}

    /**
     * Registers both Wave v1.0.66 playable MC 26.4 music discs into the caller-supplied
     * {@link DeferredRegister.Items} using {@link net.minecraft.world.item.Item.Properties#jukeboxPlayable(ResourceKey)}.
     */
    public static RegisteredMusicDiscsV8 register(DeferredRegister.Items items) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");
        DeferredItem<LatexMusicDiscItem> crystalCaverns = registerDisc(items, CRYSTAL_CAVERNS_SPEC);
        DeferredItem<LatexMusicDiscItem> eclipsePantheon = registerDisc(items, ECLIPSE_PANTHEON_SPEC);

        RegisteredMusicDiscsV8 result = new RegisteredMusicDiscsV8(crystalCaverns, eclipsePantheon);
        registered = result;
        return result;
    }

    /** Returns the most recently registered V8 music disc holders, or {@code null} if not yet wired. */
    public static RegisteredMusicDiscsV8 getRegistered() {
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
    public record RegisteredMusicDiscsV8(
            DeferredItem<LatexMusicDiscItem> crystalCaverns,
            DeferredItem<LatexMusicDiscItem> eclipsePantheon
    ) {
        public List<DeferredItem<LatexMusicDiscItem>> asList() {
            return List.of(crystalCaverns, eclipsePantheon);
        }
    }
}
