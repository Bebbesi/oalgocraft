package com.latexcraft.v2;

import net.minecraft.core.registries.Registries;
import net.minecraft.sounds.SoundEvent;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Sound event registrations for all 18 LatexCraft v2.0 SFX.
 *
 * <p>Hooked into the mod event bus by {@code w5-int-registries} via {@link #register(IEventBus)}.
 */
public final class ModSoundsV2 {
    public static final DeferredRegister<SoundEvent> SOUNDS =
            DeferredRegister.create(Registries.SOUND_EVENT, ModIdsV2.MOD_ID);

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
