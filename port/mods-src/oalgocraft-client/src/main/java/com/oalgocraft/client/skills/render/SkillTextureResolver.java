package com.oalgocraft.client.skills.render;

import com.oalgocraft.client.skills.model.BranchMeta;
import com.oalgocraft.client.skills.model.NodeMeta;
import com.oalgocraft.client.skills.model.SkillNodeState;
import java.util.HashMap;
import java.util.Map;
import java.util.function.Predicate;
import net.minecraft.client.Minecraft;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.ResourceManager;

/**
 * Zero-per-frame-I/O resolver and presence cache for Wave 10 standalone PNG skill frames
 * ({@code 48x48}) and icons ({@code 32x32}) under {@code oalgocraft:textures/gui/skills/*.png}.
 *
 * <p>Safely handles missing textures and headless unit-test environments without throwing,
 * allowing {@link ConstellationCanvasRenderer} to fall back gracefully to tinted geometric
 * gem diamonds whenever a texture resource is absent.
 */
public final class SkillTextureResolver {

    /** Resolution result distinguishing pre-colored state frames from neutral tintable fallback frames. */
    public record ResolvedFrame(Identifier textureId, boolean neutralTintMask) {}

    private final Predicate<Identifier> existenceProbe;
    private final Map<String, Identifier> parsedIdCache = new HashMap<>(160);
    private final Map<Identifier, Boolean> existenceCache = new HashMap<>(160);

    public SkillTextureResolver() {
        this(SkillTextureResolver::defaultResourceExists);
    }

    /** Package/test constructor with an injectable resource presence probe. */
    public SkillTextureResolver(Predicate<Identifier> existenceProbe) {
        this.existenceProbe = existenceProbe != null ? existenceProbe : id -> false;
    }

    /**
     * Resolves the {@code 48x48} frame texture for {@code node} and {@code state}.
     * Prefers the W10 state-specific frame ({@code frame_<tier>_<state>.png}), falling back
     * to the neutral tintable mask ({@code frame_<tier>.png}), or {@code null} if neither exists.
     */
    public ResolvedFrame resolveFrame(NodeMeta node, SkillNodeState state) {
        if (node == null) {
            return null;
        }
        Identifier stateId = resolveExisting(node.frameTexture(state));
        if (stateId != null) {
            return new ResolvedFrame(stateId, false);
        }
        Identifier neutralId = resolveExisting(node.neutralFrameTexture());
        if (neutralId != null) {
            return new ResolvedFrame(neutralId, true);
        }
        return null;
    }

    /**
     * Resolves a {@code 32x32} node glyph or bridge icon texture, returning {@code null}
     * if blank, malformed, or absent from the active resource packs.
     */
    public Identifier resolveIcon(String rawTexturePath) {
        return resolveExisting(rawTexturePath);
    }

    /**
     * Resolves a {@code 32x32} branch emblem texture, returning {@code null} if absent.
     */
    public Identifier resolveBranchEmblem(BranchMeta branch) {
        return branch == null ? null : resolveExisting(branch.emblemIcon());
    }

    /** Clears parsed identifier and resource-presence caches (call on screen removal or reload). */
    public void clearCache() {
        parsedIdCache.clear();
        existenceCache.clear();
    }

    public int cachedTextureCount() {
        return existenceCache.size();
    }

    private Identifier resolveExisting(String rawPath) {
        if (rawPath == null || rawPath.isBlank()) {
            return null;
        }
        Identifier id;
        if (parsedIdCache.containsKey(rawPath)) {
            id = parsedIdCache.get(rawPath);
        } else {
            id = parseIdentifierSafe(rawPath);
            parsedIdCache.put(rawPath, id);
        }
        if (id == null) {
            return null;
        }
        Boolean exists = existenceCache.get(id);
        if (exists == null) {
            boolean present;
            try {
                present = existenceProbe.test(id);
            } catch (Throwable ignored) {
                present = false;
            }
            exists = Boolean.valueOf(present);
            existenceCache.put(id, exists);
        }
        return exists.booleanValue() ? id : null;
    }

    private static Identifier parseIdentifierSafe(String rawPath) {
        try {
            return Identifier.tryParse(rawPath.trim());
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static boolean defaultResourceExists(Identifier id) {
        try {
            Minecraft mc = Minecraft.getInstance();
            if (mc == null) {
                return false;
            }
            ResourceManager manager = mc.getResourceManager();
            return manager != null && manager.getResource(id).isPresent();
        } catch (Throwable ignored) {
            return false;
        }
    }
}
