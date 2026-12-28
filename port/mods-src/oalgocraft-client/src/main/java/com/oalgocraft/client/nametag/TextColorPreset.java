package com.oalgocraft.client.nametag;

import java.util.Locale;

public enum TextColorPreset {
    THEME("theme", "Tema", "\u00a7b", -1),
    WHITE("white", "Bianco", "\u00a7f", 0xFFFFFF),
    CYAN("cyan", "Ciano", "\u00a7b", 0x2EE6FF),
    CYBER_YELLOW("yellow", "Giallo Cyber", "\u00a7e", 0xFCEE0A),
    MAGENTA("magenta", "Magenta", "\u00a7d", 0xFF2A6D),
    EMERALD("emerald", "Verde Neon", "\u00a7a", 0x00FF88),
    SAKURA("pink", "Rosa", "\u00a7d", 0xFF7EB6),
    GOLD("gold", "Oro", "\u00a76", 0xFFD166);

    private static final TextColorPreset[] VALUES = values();

    public final String key;
    public final String displayName;
    public final String colorCode;
    public final int rgb;

    TextColorPreset(String key, String displayName, String colorCode, int rgb) {
        this.key = key;
        this.displayName = displayName;
        this.colorCode = colorCode;
        this.rgb = rgb;
    }

    public TextColorPreset next() {
        return VALUES[(this.ordinal() + 1) % VALUES.length];
    }

    public static TextColorPreset fromKey(String raw) {
        if (raw == null || raw.isBlank()) return THEME;
        String norm = raw.trim().toLowerCase(Locale.ROOT);
        for (TextColorPreset p : VALUES) {
            if (p.key.equals(norm)) return p;
        }
        return THEME;
    }
}
