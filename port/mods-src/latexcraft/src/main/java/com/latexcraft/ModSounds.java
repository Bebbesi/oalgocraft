package com.latexcraft;

import net.minecraft.sounds.SoundEvent;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Sound event registrations matching {@code assets/latexcraft/sounds.json}.
 */
public final class ModSounds {
    public static final DeferredHolder<SoundEvent, SoundEvent> WHIP_CRACK =
            register(ModIds.WHIP_CRACK);

    public static final DeferredHolder<SoundEvent, SoundEvent> HEEL_CLICK =
            register(ModIds.HEEL_CLICK);

    public static final DeferredHolder<SoundEvent, SoundEvent> GOO_SQUELCH =
            register(ModIds.GOO_SQUELCH);

    public static final DeferredHolder<SoundEvent, SoundEvent> RUBBER_BOUNCE =
            register(ModIds.RUBBER_BOUNCE);

    public static final DeferredHolder<SoundEvent, SoundEvent> GAS_MASK_BREATH =
            register(ModIds.GAS_MASK_BREATH);

    public static final DeferredHolder<SoundEvent, SoundEvent> LATEX_SQUEAK =
            register(ModIds.LATEX_SQUEAK);

    public static final DeferredHolder<SoundEvent, SoundEvent> BATON_SHOCK =
            register(ModIds.BATON_SHOCK);

    public static final DeferredHolder<SoundEvent, SoundEvent> LEASH_ATTACH =
            register(ModIds.LEASH_ATTACH);

    private ModSounds() {}

    private static DeferredHolder<SoundEvent, SoundEvent> register(String id) {
        return ModRegistries.SOUNDS.register(id, () -> SoundEvent.createVariableRangeEvent(ModIds.id(id)));
    }

    /** Ensures static sound registrations execute during mod init. */
    public static void init() {}
}
