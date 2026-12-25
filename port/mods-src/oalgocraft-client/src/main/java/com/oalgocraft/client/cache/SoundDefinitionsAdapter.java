package com.oalgocraft.client.cache;

import net.minecraft.client.resources.sounds.Sound;
import net.minecraft.client.resources.sounds.SoundEventRegistration;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.contents.TranslatableContents;
import net.minecraft.resources.Identifier;
import net.minecraft.util.valueproviders.ConstantFloat;

import java.util.ArrayList;
import java.util.List;

/**
 * Converts between Minecraft {@link SoundEventRegistration}/{@link Sound} instances
 * and {@link SoundDefinitionsDiskCache} pure-Java records.
 */
public final class SoundDefinitionsAdapter {
    private SoundDefinitionsAdapter() {}

    public static SoundDefinitionsDiskCache.CachedRegistration fromRegistration(
            Identifier eventLoc, SoundEventRegistration reg) {
        String sub = null;
        Component subComp = reg.getSubtitle();
        if (subComp != null && subComp.getContents() instanceof TranslatableContents tc) {
            sub = tc.getKey();
        }
        List<Sound> src = reg.getSounds();
        List<SoundDefinitionsDiskCache.CachedSound> cached = new ArrayList<>(src.size());
        for (Sound s : src) {
            if (!(s.getVolume() instanceof ConstantFloat) || !(s.getPitch() instanceof ConstantFloat)) {
                return null;
            }
            byte typeOrd = (byte) (s.getType() == Sound.Type.SOUND_EVENT ? 1 : 0);
            cached.add(new SoundDefinitionsDiskCache.CachedSound(
                    s.getLocation().toString(),
                    s.getVolume().sample(null),
                    s.getPitch().sample(null),
                    s.getWeight(),
                    typeOrd,
                    s.shouldStream(),
                    s.shouldPreload(),
                    s.getAttenuationDistance()
            ));
        }
        return new SoundDefinitionsDiskCache.CachedRegistration(eventLoc.toString(), reg.isReplace(), sub, cached);
    }

    public static Identifier eventIdentifier(SoundDefinitionsDiskCache.CachedRegistration entry) {
        return Identifier.parse(entry.eventLocation());
    }

    public static SoundEventRegistration toRegistration(SoundDefinitionsDiskCache.CachedRegistration entry) {
        List<SoundDefinitionsDiskCache.CachedSound> src = entry.sounds();
        List<Sound> out = new ArrayList<>(src.size());
        for (SoundDefinitionsDiskCache.CachedSound cs : src) {
            Sound.Type type = (cs.typeOrdinal() == 1) ? Sound.Type.SOUND_EVENT : Sound.Type.FILE;
            out.add(new Sound(
                    Identifier.parse(cs.location()),
                    ConstantFloat.of(cs.volume()),
                    ConstantFloat.of(cs.pitch()),
                    cs.weight(),
                    type,
                    cs.stream(),
                    cs.preload(),
                    cs.attenuationDistance()
            ));
        }
        return new SoundEventRegistration(out, entry.replace(), entry.subtitleKey());
    }
}
