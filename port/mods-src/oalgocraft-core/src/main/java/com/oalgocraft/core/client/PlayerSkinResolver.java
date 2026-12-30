package com.oalgocraft.core.client;

import com.mojang.authlib.GameProfile;
import com.mojang.authlib.properties.PropertyMap;
import dev.ftb.mods.ftblibrary.icon.FaceIcon;
import dev.ftb.mods.ftblibrary.icon.ImageIcon;
import java.lang.ref.Reference;
import java.lang.ref.ReferenceQueue;
import java.lang.ref.WeakReference;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientPacketListener;
import net.minecraft.client.multiplayer.PlayerInfo;
import net.minecraft.client.renderer.PlayerSkinRenderCache;
import net.minecraft.client.resources.DefaultPlayerSkin;
import net.minecraft.core.ClientAsset;
import net.minecraft.resources.Identifier;
import net.minecraft.server.Services;
import net.minecraft.server.players.ProfileResolver;
import net.minecraft.world.entity.player.PlayerSkin;
import net.minecraft.world.item.component.ResolvableProfile;

/**
 * Resolves player skins cleanly on {@code online-mode=false} + SkinRestorer servers where
 * Gravestone and FTB Library otherwise look up offline UUIDs against Mojang and fall back to
 * default Steve/Alex skins forever.
 *
 * <p>Resolution priority:
 * <ol>
 *   <li>Live {@link ClientPacketListener#getPlayerInfo(UUID)} or {@code getPlayerInfo(String)}
 *       (caches any profile carrying a {@code textures} property for later offline lookup).</li>
 *   <li>Session-cached {@link GameProfile} with textures (by UUID, then lowercase username).</li>
 *   <li>Cached Mojang username-resolved {@link GameProfile} (or triggers a deduplicated async
 *       lookup once per lowercase username).</li>
 *   <li>{@link DefaultPlayerSkin#get(UUID)} / {@link DefaultPlayerSkin#getDefaultSkin()}.</li>
 * </ol>
 */
public final class PlayerSkinResolver {
    static final int MAX_CACHE_ENTRIES = 2048;

    private static final Map<UUID, String> KNOWN_NAMES = new ConcurrentHashMap<>();
    private static final Map<UUID, GameProfile> SESSION_PROFILES_BY_UUID = new ConcurrentHashMap<>();
    private static final Map<String, GameProfile> SESSION_PROFILES_BY_NAME = new ConcurrentHashMap<>();
    private static final Map<String, GameProfile> MOJANG_NAME_RESOLVED = new ConcurrentHashMap<>();
    private static final Set<String> MOJANG_NAME_ATTEMPTED = ConcurrentHashMap.newKeySet();
    private static final ReferenceQueue<Object> FACE_APPLIED_QUEUE = new ReferenceQueue<>();
    private static final ConcurrentHashMap<WeakIdentityKey, Identifier> FACE_APPLIED_TEXTURE =
            new ConcurrentHashMap<>();

    private static final class WeakIdentityKey extends WeakReference<Object> {
        private final int identityHash;

        WeakIdentityKey(Object referent, ReferenceQueue<Object> queue) {
            super(referent, queue);
            this.identityHash = System.identityHashCode(referent);
        }

        @Override
        public int hashCode() {
            return identityHash;
        }

        @Override
        public boolean equals(Object obj) {
            if (this == obj) {
                return true;
            }
            if (!(obj instanceof WeakIdentityKey other)) {
                return false;
            }
            Object referent = get();
            return referent != null && referent == other.get();
        }
    }

    private static void drainClearedFaceIcons() {
        Reference<?> cleared;
        while ((cleared = FACE_APPLIED_QUEUE.poll()) != null) {
            FACE_APPLIED_TEXTURE.remove(cleared);
        }
    }

    /**
     * Records {@code tex} as applied to {@code icon} using GC-safe reference-identity keys
     * (never invoking {@code icon.hashCode()} or {@code icon.equals(Object)}), returning
     * {@code true} when {@code tex} is non-null and differs from the previously applied texture.
     */
    static boolean claimFaceIconTexture(Object icon, Identifier tex) {
        drainClearedFaceIcons();
        if (icon == null || tex == null) {
            return false;
        }
        WeakIdentityKey lookup = new WeakIdentityKey(icon, null);
        Identifier prev = FACE_APPLIED_TEXTURE.get(lookup);
        if (!shouldApplyTexture(prev, tex)) {
            return false;
        }
        Identifier previous = FACE_APPLIED_TEXTURE.put(new WeakIdentityKey(icon, FACE_APPLIED_QUEUE), tex);
        return shouldApplyTexture(previous, tex);
    }

    private PlayerSkinResolver() {}

    /** Releases session-scoped player profile caches on client disconnect. */
    public static void clearSession() {
        KNOWN_NAMES.clear();
        SESSION_PROFILES_BY_UUID.clear();
        SESSION_PROFILES_BY_NAME.clear();
        MOJANG_NAME_RESOLVED.clear();
        MOJANG_NAME_ATTEMPTED.clear();
        FACE_APPLIED_TEXTURE.clear();
        while (FACE_APPLIED_QUEUE.poll() != null) {
            // Drain stale WeakReferences after clearing the backing map.
        }
    }

    /** Pure-Java helper: normalizes a player name for case-insensitive cache keys. */
    public static String normalizeName(String rawName) {
        if (rawName == null) {
            return null;
        }
        String trimmed = rawName.trim();
        if (trimmed.isEmpty() || trimmed.length() > 16) {
            return null;
        }
        return trimmed.toLowerCase(Locale.ROOT);
    }

    /** Pure-Java helper: returns {@code true} when a new texture should be applied to an icon. */
    public static boolean shouldApplyTexture(Identifier previous, Identifier candidate) {
        return candidate != null && !Objects.equals(previous, candidate);
    }

    /** Pure-Java helper: returns {@code true} when a profile carries at least one {@code textures} property. */
    public static boolean hasTextures(GameProfile profile) {
        if (profile == null) {
            return false;
        }
        PropertyMap properties = profile.properties();
        return properties != null && !properties.get("textures").isEmpty();
    }

    /** Remembers a UUID-to-username mapping (for example from a gravestone's {@code Death} record). */
    public static void rememberName(UUID uuid, String rawName) {
        if (uuid == null || rawName == null) {
            return;
        }
        String trimmed = rawName.trim();
        if (trimmed.isEmpty() || trimmed.length() > 16) {
            return;
        }
        if (KNOWN_NAMES.size() < MAX_CACHE_ENTRIES || KNOWN_NAMES.containsKey(uuid)) {
            KNOWN_NAMES.put(uuid, trimmed);
        }
    }

    /** Resolves the best available {@link PlayerSkin} for the given player UUID and optional name. */
    public static PlayerSkin resolveSkin(UUID uuid, String rawName) {
        if (uuid != null && rawName != null) {
            rememberName(uuid, rawName);
        }
        String effectiveName = rawName;
        if ((effectiveName == null || effectiveName.isBlank()) && uuid != null) {
            effectiveName = KNOWN_NAMES.get(uuid);
        }
        String lowerName = normalizeName(effectiveName);
        String trimmedName = effectiveName != null ? effectiveName.trim() : null;

        Minecraft mc = Minecraft.getInstance();
        if (mc == null) {
            return uuid != null ? DefaultPlayerSkin.get(uuid) : DefaultPlayerSkin.getDefaultSkin();
        }

        // 1. Live tab-list / ClientPacketListener PlayerInfo (SkinRestorer injects textures here).
        ClientPacketListener connection = mc.getConnection();
        if (connection != null) {
            PlayerInfo info = uuid != null ? connection.getPlayerInfo(uuid) : null;
            if (info == null && trimmedName != null && lowerName != null) {
                info = connection.getPlayerInfo(trimmedName);
            }
            if (info != null) {
                GameProfile liveProfile = info.getProfile();
                if (hasTextures(liveProfile)) {
                    cacheSessionProfile(uuid, liveProfile, lowerName);
                }
                PlayerSkin liveSkin = info.getSkin();
                if (liveSkin != null) {
                    return liveSkin;
                }
                if (hasTextures(liveProfile)) {
                    PlayerSkin fromCache = skinFromProfile(mc, liveProfile);
                    if (fromCache != null) {
                        return fromCache;
                    }
                }
            }
        }

        // 2. Session-cached profile with textures (keeps skins visible after players disconnect).
        GameProfile cached = uuid != null ? SESSION_PROFILES_BY_UUID.get(uuid) : null;
        if (cached == null && lowerName != null) {
            cached = SESSION_PROFILES_BY_NAME.get(lowerName);
        }
        if (hasTextures(cached)) {
            PlayerSkin fromCache = skinFromProfile(mc, cached);
            if (fromCache != null) {
                return fromCache;
            }
        }

        // 3. Offline Mojang lookup by username (handles players never seen online this session).
        if (lowerName != null && trimmedName != null) {
            GameProfile resolved = MOJANG_NAME_RESOLVED.get(lowerName);
            if (hasTextures(resolved)) {
                PlayerSkin fromCache = skinFromProfile(mc, resolved);
                if (fromCache != null) {
                    return fromCache;
                }
            } else {
                triggerAsyncNameLookup(mc, lowerName, trimmedName);
            }
        }

        // 4. Default skin fallback.
        return uuid != null ? DefaultPlayerSkin.get(uuid) : DefaultPlayerSkin.getDefaultSkin();
    }

    /** Updates an FTB Library {@link FaceIcon} whenever the resolved skin texture changes. */
    public static void refreshFaceIcon(FaceIcon icon) {
        if (icon == null || icon.profile == null) {
            return;
        }
        UUID uuid = icon.profile.id();
        String name = icon.profile.name();
        if (uuid != null && name != null) {
            rememberName(uuid, name);
        }
        PlayerSkin skin = resolveSkin(uuid, name);
        if (skin == null) {
            return;
        }
        ClientAsset.Texture body = skin.body();
        if (body == null) {
            return;
        }
        Identifier tex = body.texturePath();
        if (claimFaceIconTexture(icon, tex)) {
            icon.setSkin(new ImageIcon(tex));
        }
    }

    private static void cacheSessionProfile(UUID lookupUuid, GameProfile profile, String lowerName) {
        if (profile == null) {
            return;
        }
        if (lookupUuid != null
                && (SESSION_PROFILES_BY_UUID.size() < MAX_CACHE_ENTRIES
                        || SESSION_PROFILES_BY_UUID.containsKey(lookupUuid))) {
            SESSION_PROFILES_BY_UUID.put(lookupUuid, profile);
        }
        UUID profileId = profile.id();
        if (profileId != null
                && (SESSION_PROFILES_BY_UUID.size() < MAX_CACHE_ENTRIES
                        || SESSION_PROFILES_BY_UUID.containsKey(profileId))) {
            SESSION_PROFILES_BY_UUID.put(profileId, profile);
        }
        String key = lowerName != null ? lowerName : normalizeName(profile.name());
        if (key != null
                && (SESSION_PROFILES_BY_NAME.size() < MAX_CACHE_ENTRIES
                        || SESSION_PROFILES_BY_NAME.containsKey(key))) {
            SESSION_PROFILES_BY_NAME.put(key, profile);
        }
    }

    private static PlayerSkin skinFromProfile(Minecraft mc, GameProfile profile) {
        PlayerSkinRenderCache cache = mc.playerSkinRenderCache();
        if (cache == null) {
            return null;
        }
        PlayerSkinRenderCache.RenderInfo info = cache.getOrDefault(ResolvableProfile.createResolved(profile));
        return info != null ? info.playerSkin() : null;
    }

    private static void triggerAsyncNameLookup(Minecraft mc, String lowerName, String trimmedName) {
        if (MOJANG_NAME_ATTEMPTED.size() >= MAX_CACHE_ENTRIES) {
            return;
        }
        if (!MOJANG_NAME_ATTEMPTED.add(lowerName)) {
            return;
        }
        Services services = mc.services();
        if (services == null) {
            return;
        }
        ProfileResolver resolver = services.profileResolver();
        if (resolver == null) {
            return;
        }
        try {
            ResolvableProfile.createUnresolved(trimmedName)
                    .resolveProfile(resolver)
                    .whenComplete((profile, error) -> {
                        if (error == null && hasTextures(profile)) {
                            if (MOJANG_NAME_RESOLVED.size() < MAX_CACHE_ENTRIES
                                    || MOJANG_NAME_RESOLVED.containsKey(lowerName)) {
                                MOJANG_NAME_RESOLVED.put(lowerName, profile);
                            }
                        }
                    });
        } catch (RuntimeException ignored) {
            // Leave name marked attempted so failing resolvers do not spam every frame.
        }
    }
}
