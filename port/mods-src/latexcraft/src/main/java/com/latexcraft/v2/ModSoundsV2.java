package com.latexcraft.v2;

import java.util.List;
import net.minecraft.core.registries.Registries;
import net.minecraft.sounds.SoundEvent;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Sound event registrations for all 57 LatexCraft v2.0 + v1.0.56 + Phase 5 Studio DSP SFX
 * (18 upgraded v2.0 sounds + 33 v1.0.56 rain, ambience, predator, and apparatus sounds
 * + 6 Phase 5 studio soundscape block, cave reverb/drip, and crystal chime sounds).
 *
 * <p>Hooked into the mod event bus via {@link #register(IEventBus)}.
 */
public final class ModSoundsV2 {
    public static final DeferredRegister<SoundEvent> SOUNDS =
            DeferredRegister.create(Registries.SOUND_EVENT, ModIdsV2.MOD_ID);

    // -------------------------------------------------------------------------
    // Upgraded LatexCraft v2.0 Sound Events (18)
    // -------------------------------------------------------------------------

    public static final DeferredHolder<SoundEvent, SoundEvent> VACBED_HISS =
            registerSound(ModIdsV2.VACBED_HISS);

    public static final DeferredHolder<SoundEvent, SoundEvent> VACBED_SEAL =
            registerSound(ModIdsV2.VACBED_SEAL);

    public static final DeferredHolder<SoundEvent, SoundEvent> TANK_SPLASH_BLACK =
            registerSound(ModIdsV2.TANK_SPLASH_BLACK);

    public static final DeferredHolder<SoundEvent, SoundEvent> TANK_SPLASH_WHITE =
            registerSound(ModIdsV2.TANK_SPLASH_WHITE);

    public static final DeferredHolder<SoundEvent, SoundEvent> ROPE_LAUNCH =
            registerSound(ModIdsV2.ROPE_LAUNCH);

    public static final DeferredHolder<SoundEvent, SoundEvent> ROPE_STAKE_PLANT =
            registerSound(ModIdsV2.ROPE_STAKE_PLANT);

    public static final DeferredHolder<SoundEvent, SoundEvent> ROPE_SNAP =
            registerSound(ModIdsV2.ROPE_SNAP);

    public static final DeferredHolder<SoundEvent, SoundEvent> BOLAS_THROW =
            registerSound(ModIdsV2.BOLAS_THROW);

    public static final DeferredHolder<SoundEvent, SoundEvent> BOLAS_CAGE_SLAM =
            registerSound(ModIdsV2.BOLAS_CAGE_SLAM);

    public static final DeferredHolder<SoundEvent, SoundEvent> CROSS_LATCH =
            registerSound(ModIdsV2.CROSS_LATCH);

    public static final DeferredHolder<SoundEvent, SoundEvent> SHOWER_SPRAY =
            registerSound(ModIdsV2.SHOWER_SPRAY);

    public static final DeferredHolder<SoundEvent, SoundEvent> PET_BOWL_LAP =
            registerSound(ModIdsV2.PET_BOWL_LAP);

    public static final DeferredHolder<SoundEvent, SoundEvent> PORTAL_HUM =
            registerSound(ModIdsV2.PORTAL_HUM);

    public static final DeferredHolder<SoundEvent, SoundEvent> CULTIST_CHANT =
            registerSound(ModIdsV2.CULTIST_CHANT);

    public static final DeferredHolder<SoundEvent, SoundEvent> LEVIATHAN_ROAR =
            registerSound(ModIdsV2.LEVIATHAN_ROAR);

    public static final DeferredHolder<SoundEvent, SoundEvent> LEVIATHAN_TENTACLE_SLAM =
            registerSound(ModIdsV2.LEVIATHAN_TENTACLE_SLAM);

    public static final DeferredHolder<SoundEvent, SoundEvent> LATEX_TREE_FRUIT_POP =
            registerSound(ModIdsV2.LATEX_TREE_FRUIT_POP);

    public static final DeferredHolder<SoundEvent, SoundEvent> GOO_HEAL_PULSE =
            registerSound(ModIdsV2.GOO_HEAL_PULSE);

    // -------------------------------------------------------------------------
    // Night Goo-Orb Rain FX (2)
    // -------------------------------------------------------------------------

    public static final DeferredHolder<SoundEvent, SoundEvent> GOO_RAIN_WHISTLE =
            registerSound(ModIdsV2.GOO_RAIN_WHISTLE);

    public static final DeferredHolder<SoundEvent, SoundEvent> GOO_RAIN_SPLASH =
            registerSound(ModIdsV2.GOO_RAIN_SPLASH);

    // -------------------------------------------------------------------------
    // Dimension Ambience (3)
    // -------------------------------------------------------------------------

    public static final DeferredHolder<SoundEvent, SoundEvent> DIM_AMBIENT_WIND =
            registerSound(ModIdsV2.DIM_AMBIENT_WIND);

    public static final DeferredHolder<SoundEvent, SoundEvent> DIM_AMBIENT_DRIP =
            registerSound(ModIdsV2.DIM_AMBIENT_DRIP);

    public static final DeferredHolder<SoundEvent, SoundEvent> DIM_CRYSTAL_CHIME =
            registerSound(ModIdsV2.DIM_CRYSTAL_CHIME);

    // -------------------------------------------------------------------------
    // Predators Pack A: Prowler, Weaver, Swooper (12)
    // -------------------------------------------------------------------------

    public static final DeferredHolder<SoundEvent, SoundEvent> PROWLER_IDLE =
            registerSound(ModIdsV2.PROWLER_IDLE);

    public static final DeferredHolder<SoundEvent, SoundEvent> PROWLER_POUNCE =
            registerSound(ModIdsV2.PROWLER_POUNCE);

    public static final DeferredHolder<SoundEvent, SoundEvent> PROWLER_HURT =
            registerSound(ModIdsV2.PROWLER_HURT);

    public static final DeferredHolder<SoundEvent, SoundEvent> PROWLER_DEATH =
            registerSound(ModIdsV2.PROWLER_DEATH);

    public static final DeferredHolder<SoundEvent, SoundEvent> WEAVER_IDLE =
            registerSound(ModIdsV2.WEAVER_IDLE);

    public static final DeferredHolder<SoundEvent, SoundEvent> WEAVER_SPIT =
            registerSound(ModIdsV2.WEAVER_SPIT);

    public static final DeferredHolder<SoundEvent, SoundEvent> WEAVER_HURT =
            registerSound(ModIdsV2.WEAVER_HURT);

    public static final DeferredHolder<SoundEvent, SoundEvent> WEAVER_DEATH =
            registerSound(ModIdsV2.WEAVER_DEATH);

    public static final DeferredHolder<SoundEvent, SoundEvent> SWOOPER_IDLE =
            registerSound(ModIdsV2.SWOOPER_IDLE);

    public static final DeferredHolder<SoundEvent, SoundEvent> SWOOPER_SWOOP =
            registerSound(ModIdsV2.SWOOPER_SWOOP);

    public static final DeferredHolder<SoundEvent, SoundEvent> SWOOPER_HURT =
            registerSound(ModIdsV2.SWOOPER_HURT);

    public static final DeferredHolder<SoundEvent, SoundEvent> SWOOPER_DEATH =
            registerSound(ModIdsV2.SWOOPER_DEATH);

    // -------------------------------------------------------------------------
    // Predators Pack B: Juggernaut, Sentinel, Hound (12)
    // -------------------------------------------------------------------------

    public static final DeferredHolder<SoundEvent, SoundEvent> JUGGERNAUT_IDLE =
            registerSound(ModIdsV2.JUGGERNAUT_IDLE);

    public static final DeferredHolder<SoundEvent, SoundEvent> JUGGERNAUT_SLAM =
            registerSound(ModIdsV2.JUGGERNAUT_SLAM);

    public static final DeferredHolder<SoundEvent, SoundEvent> JUGGERNAUT_HURT =
            registerSound(ModIdsV2.JUGGERNAUT_HURT);

    public static final DeferredHolder<SoundEvent, SoundEvent> JUGGERNAUT_DEATH =
            registerSound(ModIdsV2.JUGGERNAUT_DEATH);

    public static final DeferredHolder<SoundEvent, SoundEvent> SENTINEL_IDLE =
            registerSound(ModIdsV2.SENTINEL_IDLE);

    public static final DeferredHolder<SoundEvent, SoundEvent> SENTINEL_BEAM =
            registerSound(ModIdsV2.SENTINEL_BEAM);

    public static final DeferredHolder<SoundEvent, SoundEvent> SENTINEL_HURT =
            registerSound(ModIdsV2.SENTINEL_HURT);

    public static final DeferredHolder<SoundEvent, SoundEvent> SENTINEL_DEATH =
            registerSound(ModIdsV2.SENTINEL_DEATH);

    public static final DeferredHolder<SoundEvent, SoundEvent> HOUND_IDLE =
            registerSound(ModIdsV2.HOUND_IDLE);

    public static final DeferredHolder<SoundEvent, SoundEvent> HOUND_BARK =
            registerSound(ModIdsV2.HOUND_BARK);

    public static final DeferredHolder<SoundEvent, SoundEvent> HOUND_HURT =
            registerSound(ModIdsV2.HOUND_HURT);

    public static final DeferredHolder<SoundEvent, SoundEvent> HOUND_DEATH =
            registerSound(ModIdsV2.HOUND_DEATH);

    // -------------------------------------------------------------------------
    // Upgraded Apparatus & Architecture (4)
    // -------------------------------------------------------------------------

    public static final DeferredHolder<SoundEvent, SoundEvent> VACBED_PUMP =
            registerSound(ModIdsV2.VACBED_PUMP);

    public static final DeferredHolder<SoundEvent, SoundEvent> TANK_DIVE_SPLASH =
            registerSound(ModIdsV2.TANK_DIVE_SPLASH);

    public static final DeferredHolder<SoundEvent, SoundEvent> TANK_HUM =
            registerSound(ModIdsV2.TANK_HUM);

    public static final DeferredHolder<SoundEvent, SoundEvent> GRATE_CLANK =
            registerSound(ModIdsV2.GRATE_CLANK);

    // -------------------------------------------------------------------------
    // Phase 5 Studio Soundscape Expansion: Blocks, Cave Reverb & Crystals (6)
    // -------------------------------------------------------------------------

    public static final String VALVE_WHEEL_TURN_ID = "valve_wheel_turn";
    public static final String MONITOR_TERMINAL_HUM_ID = "monitor_terminal_hum";
    public static final String SPECIMEN_JAR_PULSE_ID = "specimen_jar_pulse";
    public static final String GOO_VENT_HISS_ID = "goo_vent_hiss";
    public static final String CAVE_DEEP_RESONANCE_ID = "cave_deep_resonance";
    public static final String CRYSTAL_CLUSTER_CHIME_ID = "crystal_cluster_chime";

    public static final DeferredHolder<SoundEvent, SoundEvent> VALVE_WHEEL_TURN =
            registerSound(VALVE_WHEEL_TURN_ID);

    public static final DeferredHolder<SoundEvent, SoundEvent> MONITOR_TERMINAL_HUM =
            registerSound(MONITOR_TERMINAL_HUM_ID);

    public static final DeferredHolder<SoundEvent, SoundEvent> SPECIMEN_JAR_PULSE =
            registerSound(SPECIMEN_JAR_PULSE_ID);

    public static final DeferredHolder<SoundEvent, SoundEvent> GOO_VENT_HISS =
            registerSound(GOO_VENT_HISS_ID);

    public static final DeferredHolder<SoundEvent, SoundEvent> CAVE_DEEP_RESONANCE =
            registerSound(CAVE_DEEP_RESONANCE_ID);

    public static final DeferredHolder<SoundEvent, SoundEvent> CRYSTAL_CLUSTER_CHIME =
            registerSound(CRYSTAL_CLUSTER_CHIME_ID);

    /** Canonical list of all 6 Phase 5 studio soundscape event paths. */
    public static final List<String> PHASE5_STUDIO_SOUND_IDS = List.of(
            VALVE_WHEEL_TURN_ID,
            MONITOR_TERMINAL_HUM_ID,
            SPECIMEN_JAR_PULSE_ID,
            GOO_VENT_HISS_ID,
            CAVE_DEEP_RESONANCE_ID,
            CRYSTAL_CLUSTER_CHIME_ID
    );

    // -------------------------------------------------------------------------
    // Track E (V3) Aquatic, Cave, Tentacle & 4-Boss Studio Audio Expansion (12)
    // -------------------------------------------------------------------------

    public static final DeferredHolder<SoundEvent, SoundEvent> V3_AQUATIC_GLIDE_BUBBLE =
            registerSound(ModIdsV2.V3_AQUATIC_GLIDE_BUBBLE);
    public static final DeferredHolder<SoundEvent, SoundEvent> V3_TENTACLE_WHIP_SLITHER =
            registerSound(ModIdsV2.V3_TENTACLE_WHIP_SLITHER);
    public static final DeferredHolder<SoundEvent, SoundEvent> V3_CAVE_LURKER_SCREECH =
            registerSound(ModIdsV2.V3_CAVE_LURKER_SCREECH);
    public static final DeferredHolder<SoundEvent, SoundEvent> V3_SOVEREIGN_ROAR =
            registerSound(ModIdsV2.V3_SOVEREIGN_ROAR);
    public static final DeferredHolder<SoundEvent, SoundEvent> V3_BROODMOTHER_ROAR =
            registerSound(ModIdsV2.V3_BROODMOTHER_ROAR);
    public static final DeferredHolder<SoundEvent, SoundEvent> V3_WARDEN_ROAR =
            registerSound(ModIdsV2.V3_WARDEN_ROAR);
    public static final DeferredHolder<SoundEvent, SoundEvent> V3_HYDRA_ROAR =
            registerSound(ModIdsV2.V3_HYDRA_ROAR);
    public static final DeferredHolder<SoundEvent, SoundEvent> V3_SOVEREIGN_PHASE_TRANSITION =
            registerSound(ModIdsV2.V3_SOVEREIGN_PHASE_TRANSITION);
    public static final DeferredHolder<SoundEvent, SoundEvent> V3_BROODMOTHER_PHASE_TRANSITION =
            registerSound(ModIdsV2.V3_BROODMOTHER_PHASE_TRANSITION);
    public static final DeferredHolder<SoundEvent, SoundEvent> V3_WARDEN_PHASE_TRANSITION =
            registerSound(ModIdsV2.V3_WARDEN_PHASE_TRANSITION);
    public static final DeferredHolder<SoundEvent, SoundEvent> V3_HYDRA_PHASE_TRANSITION =
            registerSound(ModIdsV2.V3_HYDRA_PHASE_TRANSITION);
    public static final DeferredHolder<SoundEvent, SoundEvent> V3_BOSS_DEFEAT_FANFARE =
            registerSound(ModIdsV2.V3_BOSS_DEFEAT_FANFARE);

    // -------------------------------------------------------------------------
    // Wave v1.0.61 Track G/H Studio Audio Expansion (8)
    // -------------------------------------------------------------------------

    public static final DeferredHolder<SoundEvent, SoundEvent> V3_WHIP_LASH =
            registerSound(ModIdsV2.V3_WHIP_LASH);
    public static final DeferredHolder<SoundEvent, SoundEvent> V3_CRYSTAL_SHATTER =
            registerSound(ModIdsV2.V3_CRYSTAL_SHATTER);
    public static final DeferredHolder<SoundEvent, SoundEvent> V3_ARC_LANCE_BEAM =
            registerSound(ModIdsV2.V3_ARC_LANCE_BEAM);
    public static final DeferredHolder<SoundEvent, SoundEvent> V3_SERAPH_DASH =
            registerSound(ModIdsV2.V3_SERAPH_DASH);
    public static final DeferredHolder<SoundEvent, SoundEvent> V3_PEDESTAL_PLACE =
            registerSound(ModIdsV2.V3_PEDESTAL_PLACE);
    public static final DeferredHolder<SoundEvent, SoundEvent> V3_THRONE_CHIME =
            registerSound(ModIdsV2.V3_THRONE_CHIME);
    public static final DeferredHolder<SoundEvent, SoundEvent> V3_HOLO_HUM =
            registerSound(ModIdsV2.V3_HOLO_HUM);
    public static final DeferredHolder<SoundEvent, SoundEvent> V3_CORAL_CHIME =
            registerSound(ModIdsV2.V3_CORAL_CHIME);

    // -------------------------------------------------------------------------
    // Wave v1.0.62 Track K/L Living Wildlife SFX (6) & Dimension Music Tracks (4)
    // -------------------------------------------------------------------------

    public static final DeferredHolder<SoundEvent, SoundEvent> V4_MOTH_FLUTTER =
            registerSound(ModIdsV2.V4_MOTH_FLUTTER);
    public static final DeferredHolder<SoundEvent, SoundEvent> V4_HUMMINGBIRD_CHIRP =
            registerSound(ModIdsV2.V4_HUMMINGBIRD_CHIRP);
    public static final DeferredHolder<SoundEvent, SoundEvent> V4_PUP_SQUEAK =
            registerSound(ModIdsV2.V4_PUP_SQUEAK);
    public static final DeferredHolder<SoundEvent, SoundEvent> V4_BEETLE_CHITTER =
            registerSound(ModIdsV2.V4_BEETLE_CHITTER);
    public static final DeferredHolder<SoundEvent, SoundEvent> V4_KOI_SPLASH =
            registerSound(ModIdsV2.V4_KOI_SPLASH);
    public static final DeferredHolder<SoundEvent, SoundEvent> V4_WISP_CHIME =
            registerSound(ModIdsV2.V4_WISP_CHIME);
    public static final DeferredHolder<SoundEvent, SoundEvent> MUSIC_VELVET_TWILIGHT =
            registerSound(ModIdsV2.MUSIC_VELVET_TWILIGHT);
    public static final DeferredHolder<SoundEvent, SoundEvent> MUSIC_ABYSSAL_DEPTHS =
            registerSound(ModIdsV2.MUSIC_ABYSSAL_DEPTHS);
    public static final DeferredHolder<SoundEvent, SoundEvent> MUSIC_OBSIDIAN_CITADEL =
            registerSound(ModIdsV2.MUSIC_OBSIDIAN_CITADEL);
    public static final DeferredHolder<SoundEvent, SoundEvent> MUSIC_BOSS_SOVEREIGNS =
            registerSound(ModIdsV2.MUSIC_BOSS_SOVEREIGNS);

    // -------------------------------------------------------------------------
    // Wave v1.0.63 Apex Bosses, Predators, Altar Ritual & Alchemy SFX (8)
    // -------------------------------------------------------------------------

    public static final DeferredHolder<SoundEvent, SoundEvent> V5_EMPRESS_ROAR =
            registerSound(ModIdsV2.V5_EMPRESS_ROAR);
    public static final DeferredHolder<SoundEvent, SoundEvent> V5_EMPRESS_PHASE =
            registerSound(ModIdsV2.V5_EMPRESS_PHASE);
    public static final DeferredHolder<SoundEvent, SoundEvent> V5_COLOSSUS_ROAR =
            registerSound(ModIdsV2.V5_COLOSSUS_ROAR);
    public static final DeferredHolder<SoundEvent, SoundEvent> V5_COLOSSUS_SLAM =
            registerSound(ModIdsV2.V5_COLOSSUS_SLAM);
    public static final DeferredHolder<SoundEvent, SoundEvent> V5_WYVERN_SCREECH =
            registerSound(ModIdsV2.V5_WYVERN_SCREECH);
    public static final DeferredHolder<SoundEvent, SoundEvent> V5_ANGLER_SNAP =
            registerSound(ModIdsV2.V5_ANGLER_SNAP);
    public static final DeferredHolder<SoundEvent, SoundEvent> V5_ALTAR_RITUAL =
            registerSound(ModIdsV2.V5_ALTAR_RITUAL);
    public static final DeferredHolder<SoundEvent, SoundEvent> V5_ELIXIR_DRINK =
            registerSound(ModIdsV2.V5_ELIXIR_DRINK);

    // -------------------------------------------------------------------------
    // Wave v1.0.64 Centennial Boss 7/8 & V6 Dimension Creatures Studio SFX (10)
    // -------------------------------------------------------------------------

    public static final DeferredHolder<SoundEvent, SoundEvent> V6_BEHEMOTH_ROAR =
            registerSound(ModIdsV2.V6_BEHEMOTH_ROAR);
    public static final DeferredHolder<SoundEvent, SoundEvent> V6_BEHEMOTH_SONAR =
            registerSound(ModIdsV2.V6_BEHEMOTH_SONAR);
    public static final DeferredHolder<SoundEvent, SoundEvent> V6_BEHEMOTH_WHIRLPOOL =
            registerSound(ModIdsV2.V6_BEHEMOTH_WHIRLPOOL);
    public static final DeferredHolder<SoundEvent, SoundEvent> V6_MATRIARCH_ROAR =
            registerSound(ModIdsV2.V6_MATRIARCH_ROAR);
    public static final DeferredHolder<SoundEvent, SoundEvent> V6_MATRIARCH_BEAM =
            registerSound(ModIdsV2.V6_MATRIARCH_BEAM);
    public static final DeferredHolder<SoundEvent, SoundEvent> V6_MATRIARCH_SPIKES =
            registerSound(ModIdsV2.V6_MATRIARCH_SPIKES);
    public static final DeferredHolder<SoundEvent, SoundEvent> V6_SEAHORSE_CHIME =
            registerSound(ModIdsV2.V6_SEAHORSE_CHIME);
    public static final DeferredHolder<SoundEvent, SoundEvent> V6_CENTIPEDE_SKITTER =
            registerSound(ModIdsV2.V6_CENTIPEDE_SKITTER);
    public static final DeferredHolder<SoundEvent, SoundEvent> V6_MIMIC_AMBUSH =
            registerSound(ModIdsV2.V6_MIMIC_AMBUSH);
    public static final DeferredHolder<SoundEvent, SoundEvent> V6_MANTIS_SLASH =
            registerSound(ModIdsV2.V6_MANTIS_SLASH);

    // -------------------------------------------------------------------------
    // Wave v1.0.65 Primordial Pantheon V7 Creatures & Functional Machine SFX (8)
    // -------------------------------------------------------------------------

    public static final DeferredHolder<SoundEvent, SoundEvent> V7_RIBBON_CALL =
            registerSound(ModIdsV2.V7_RIBBON_CALL);
    public static final DeferredHolder<SoundEvent, SoundEvent> V7_BEETLE_RUMBLE =
            registerSound(ModIdsV2.V7_BEETLE_RUMBLE);
    public static final DeferredHolder<SoundEvent, SoundEvent> V7_AXOLOTL_CHIRP =
            registerSound(ModIdsV2.V7_AXOLOTL_CHIRP);
    public static final DeferredHolder<SoundEvent, SoundEvent> V7_WEAVER_SNARE =
            registerSound(ModIdsV2.V7_WEAVER_SNARE);
    public static final DeferredHolder<SoundEvent, SoundEvent> V7_MANTA_GLIDE =
            registerSound(ModIdsV2.V7_MANTA_GLIDE);
    public static final DeferredHolder<SoundEvent, SoundEvent> V7_WRAITH_CHIME =
            registerSound(ModIdsV2.V7_WRAITH_CHIME);
    public static final DeferredHolder<SoundEvent, SoundEvent> V7_BEACON_HUM =
            registerSound(ModIdsV2.V7_BEACON_HUM);
    public static final DeferredHolder<SoundEvent, SoundEvent> V7_CAULDRON_BREW =
            registerSound(ModIdsV2.V7_CAULDRON_BREW);

    // -------------------------------------------------------------------------
    // Wave v1.0.66 Grand Sovereign Apotheosis V8 Bosses, Mounts, Creatures & Dimension OSTs (12)
    // -------------------------------------------------------------------------

    public static final DeferredHolder<SoundEvent, SoundEvent> V8_ARCHON_ROAR =
            registerSound(ModIdsV2.V8_ARCHON_ROAR);
    public static final DeferredHolder<SoundEvent, SoundEvent> V8_ARCHON_VORTEX =
            registerSound(ModIdsV2.V8_ARCHON_VORTEX);
    public static final DeferredHolder<SoundEvent, SoundEvent> V8_HYDRA_ROAR =
            registerSound(ModIdsV2.V8_HYDRA_ROAR);
    public static final DeferredHolder<SoundEvent, SoundEvent> V8_HYDRA_SURGE =
            registerSound(ModIdsV2.V8_HYDRA_SURGE);
    public static final DeferredHolder<SoundEvent, SoundEvent> V8_STEED_NEIGH =
            registerSound(ModIdsV2.V8_STEED_NEIGH);
    public static final DeferredHolder<SoundEvent, SoundEvent> V8_MANTA_MOUNT_CALL =
            registerSound(ModIdsV2.V8_MANTA_MOUNT_CALL);
    public static final DeferredHolder<SoundEvent, SoundEvent> V8_FOX_CHIRP =
            registerSound(ModIdsV2.V8_FOX_CHIRP);
    public static final DeferredHolder<SoundEvent, SoundEvent> V8_OWL_HOOT =
            registerSound(ModIdsV2.V8_OWL_HOOT);
    public static final DeferredHolder<SoundEvent, SoundEvent> V8_SERPENT_HISS =
            registerSound(ModIdsV2.V8_SERPENT_HISS);
    public static final DeferredHolder<SoundEvent, SoundEvent> V8_JELLY_PULSE =
            registerSound(ModIdsV2.V8_JELLY_PULSE);
    public static final DeferredHolder<SoundEvent, SoundEvent> MUSIC_CRYSTAL_CAVERNS =
            registerSound(ModIdsV2.MUSIC_CRYSTAL_CAVERNS);
    public static final DeferredHolder<SoundEvent, SoundEvent> MUSIC_ECLIPSE_PANTHEON =
            registerSound(ModIdsV2.MUSIC_ECLIPSE_PANTHEON);

    // -------------------------------------------------------------------------
    // Wave v1.0.67 Eternal Sovereign Masterpiece V9 Deep-Cavern Creatures & Celestial FX SFX (6)
    // -------------------------------------------------------------------------

    public static final DeferredHolder<SoundEvent, SoundEvent> V9_GEODE_CRAB_CLACK =
            registerSound(ModIdsV2.V9_GEODE_CRAB_CLACK);
    public static final DeferredHolder<SoundEvent, SoundEvent> V9_MAGMA_SALAMANDER_HISS =
            registerSound(ModIdsV2.V9_MAGMA_SALAMANDER_HISS);
    public static final DeferredHolder<SoundEvent, SoundEvent> V9_SPORE_DRIFTER_HUM =
            registerSound(ModIdsV2.V9_SPORE_DRIFTER_HUM);
    public static final DeferredHolder<SoundEvent, SoundEvent> V9_GARGOYLE_SCREECH =
            registerSound(ModIdsV2.V9_GARGOYLE_SCREECH);
    public static final DeferredHolder<SoundEvent, SoundEvent> V9_SHOOTING_STAR_CHIME =
            registerSound(ModIdsV2.V9_SHOOTING_STAR_CHIME);
    public static final DeferredHolder<SoundEvent, SoundEvent> V9_GOO_RAIN_SPLASH =
            registerSound(ModIdsV2.V9_GOO_RAIN_SPLASH);

    /** Canonical list of all 33 new v1.0.56 sound event paths for Wave-1B consolidation. */
    public static final List<String> V56_NEW_SOUND_IDS = List.of(
            "goo_rain_whistle",
            "goo_rain_splash",
            "dim_ambient_wind",
            "dim_ambient_drip",
            "dim_crystal_chime",
            "prowler_idle",
            "prowler_pounce",
            "prowler_hurt",
            "prowler_death",
            "weaver_idle",
            "weaver_spit",
            "weaver_hurt",
            "weaver_death",
            "swooper_idle",
            "swooper_swoop",
            "swooper_hurt",
            "swooper_death",
            "juggernaut_idle",
            "juggernaut_slam",
            "juggernaut_hurt",
            "juggernaut_death",
            "sentinel_idle",
            "sentinel_beam",
            "sentinel_hurt",
            "sentinel_death",
            "hound_idle",
            "hound_bark",
            "hound_hurt",
            "hound_death",
            "vacbed_pump",
            "tank_dive_splash",
            "tank_hum",
            "grate_clank"
    );

    private ModSoundsV2() {}

    private static DeferredHolder<SoundEvent, SoundEvent> registerSound(String id) {
        return SOUNDS.register(id, () -> SoundEvent.createVariableRangeEvent(ModIdsV2.id(id)));
    }

    /** Attaches the v2 sound register to the mod event bus. */
    public static void register(IEventBus modEventBus) {
        SOUNDS.register(modEventBus);
    }

    /** Ensures static sound registrations execute during mod init. */
    public static void init() {}
}
