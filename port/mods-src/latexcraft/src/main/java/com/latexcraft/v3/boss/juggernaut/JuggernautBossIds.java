package com.latexcraft.v3.boss.juggernaut;

import java.util.List;
import net.minecraft.resources.Identifier;

/**
 * Canonical registry identifiers for Giant Boss #4: Ferro-Polymer Juggernaut
 * ({@code latexcraft:v3_ferro_juggernaut}), its Titan Foundry summon console, reactor core drop,
 * spawn egg, and 8 studio-calibrated industrial mech sound events.
 *
 * <p>Strictly pure-Java &amp; dedicated-server safe (zero client or registry-bootstrap coupling).
 */
public final class JuggernautBossIds {
    public static final String MOD_ID = "latexcraft";

    public static final String ENTITY_ID = "v3_ferro_juggernaut";
    public static final String SPAWN_EGG_ID = "v3_ferro_juggernaut_spawn_egg";
    public static final String SUMMON_ALTAR_ID = "v3_juggernaut_summon_altar";
    public static final String REACTOR_CORE_ID = "v3_juggernaut_reactor_core";

    // 8 Dedicated Studio 44.1kHz Mono OGG Vorbis Boss Sound Events
    public static final String SOUND_IDLE = "v3_juggernaut_idle";
    public static final String SOUND_STOMP = "v3_juggernaut_stomp";
    public static final String SOUND_CHARGE = "v3_juggernaut_charge";
    public static final String SOUND_CANNON = "v3_juggernaut_cannon";
    public static final String SOUND_SHIELD = "v3_juggernaut_shield";
    public static final String SOUND_OVERDRIVE = "v3_juggernaut_overdrive";
    public static final String SOUND_HURT = "v3_juggernaut_hurt";
    public static final String SOUND_DEATH = "v3_juggernaut_death";

    public static final List<String> ALL_SOUND_IDS = List.of(
            SOUND_IDLE,
            SOUND_STOMP,
            SOUND_CHARGE,
            SOUND_CANNON,
            SOUND_SHIELD,
            SOUND_OVERDRIVE,
            SOUND_HURT,
            SOUND_DEATH
    );

    private JuggernautBossIds() {}

    public static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(MOD_ID, path);
    }
}
