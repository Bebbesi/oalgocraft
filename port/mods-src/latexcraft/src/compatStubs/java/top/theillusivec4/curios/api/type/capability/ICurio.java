package top.theillusivec4.curios.api.type.capability;

import net.minecraft.sounds.SoundEvent;

public interface ICurio {
    record SoundInfo(SoundEvent soundEvent, float volume, float pitch) {
    }
}
