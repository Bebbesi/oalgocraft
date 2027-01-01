package com.oalgocraft.client.jei;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.function.Function;
import java.util.function.Predicate;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Hud;
import net.minecraft.client.renderer.texture.MissingTextureAtlasSprite;
import net.minecraft.client.renderer.texture.TextureAtlas;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import net.minecraft.core.Holder;
import net.minecraft.data.AtlasIds;
import net.minecraft.resources.Identifier;
import net.minecraft.world.effect.MobEffect;

/**
 * Fail-safe filter for JEED's {@code Jeed.getEffectList()} so internal technical
 * timer/debug effects and any {@link MobEffect} whose GUI atlas sprite resolves to
 * {@link MissingTextureAtlasSprite} never appear as purple/black checkerboards in JEI.
 */
public final class JeedEffectFilter {
    private JeedEffectFilter() {}

    /**
     * Returns {@code true} for internal technical mob effect paths (e.g. summon timers,
     * cooldown markers, or debug effects) that should never be displayed in JEI.
     */
    public static boolean isTechnicalEffectPath(String path) {
        if (path == null || path.isEmpty()) {
            return true;
        }
        String lower = path.toLowerCase(Locale.ROOT);
        return lower.endsWith("_timer")
                || lower.endsWith("_cooldown")
                || lower.endsWith("_marker")
                || lower.startsWith("debug_");
    }

    /**
     * Filters a JEED effect list using both technical-ID heuristics and a live GUI atlas
     * sprite presence check. If the GUI atlas is not yet stitched or unavailable, falls
     * back cleanly to the technical-ID filter without throwing.
     */
    public static List<Holder.Reference<MobEffect>> filterEffects(List<Holder.Reference<MobEffect>> effects) {
        if (effects == null || effects.isEmpty()) {
            return effects;
        }
        TextureAtlas guiAtlas = resolveGuiAtlasOrNull();
        return filterEffects(
                effects,
                holder -> holder.key().identifier().getPath(),
                holder -> guiAtlas == null || hasNonMissingSprite(guiAtlas, holder));
    }

    static <T> List<T> filterEffects(
            List<T> effects, Function<T, String> pathExtractor, Predicate<T> hasValidSprite) {
        if (effects == null || effects.isEmpty()) {
            return effects;
        }
        List<T> filtered = null;
        for (int i = 0; i < effects.size(); i++) {
            T entry = effects.get(i);
            boolean keep = entry != null
                    && !isTechnicalEffectPath(pathExtractor.apply(entry))
                    && hasValidSprite.test(entry);
            if (!keep) {
                if (filtered == null) {
                    filtered = new ArrayList<>(effects.size() - 1);
                    for (int j = 0; j < i; j++) {
                        filtered.add(effects.get(j));
                    }
                }
            } else if (filtered != null) {
                filtered.add(entry);
            }
        }
        return filtered != null ? List.copyOf(filtered) : effects;
    }

    private static TextureAtlas resolveGuiAtlasOrNull() {
        try {
            Minecraft mc = Minecraft.getInstance();
            if (mc == null || mc.getAtlasManager() == null) {
                return null;
            }
            return mc.getAtlasManager().getAtlasOrThrow(AtlasIds.GUI);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static boolean hasNonMissingSprite(TextureAtlas guiAtlas, Holder.Reference<MobEffect> holder) {
        try {
            Identifier spriteId = Hud.getMobEffectSprite(holder);
            TextureAtlasSprite sprite = guiAtlas.getSprite(spriteId);
            if (sprite == null || sprite.contents() == null) {
                return false;
            }
            return !MissingTextureAtlasSprite.getLocation().equals(sprite.contents().name());
        } catch (Throwable ignored) {
            return true;
        }
    }
}
