package com.oalgocraft.client.nametag;

import java.util.Locale;

public enum UiTheme {
    VRCHAT("vrchat", "VRChat", "\u00a7b", 0xFFFFFF, 0x990D1522, 0xCC2EE6FF, 0xCC2EE6FF, false, false, ""),
    CYBERPUNK("cyberpunk", "Cyberpunk", "\u00a7e", 0xFCEE0A, 0xCC0C0A14, 0xF0FCEE0A, 0xE6FF2A6D, true, true, "// CYBER-HUD"),
    SYNTHWAVE("synthwave", "Synthwave", "\u00a7d", 0xF4ECFF, 0xB3140A26, 0xE0FF2E97, 0xE000F5FF, false, false, ""),
    TACTICAL("tactical", "Tactical", "\u00a7a", 0xD8FFE8, 0xBA06130C, 0xDD00FF88, 0xAA00CC6A, true, true, "// TAC-HUD"),
    SAKURA("sakura", "Sakura", "\u00a7d", 0xFFF2F8, 0xAA1B0E1A, 0xDDFF7EB6, 0xCCFFD1E6, false, false, ""),
    MINIMAL("minimal", "Minimal", "\u00a77", 0xFFFFFF, 0x880D1015, 0x66DCE6F0, 0x44DCE6F0, false, false, "");

    private static final UiTheme[] VALUES = values();

    public final String key;
    public final String displayName;
    public final String colorCode;
    public final int defaultTextRgb;
    public final int panelBgArgb;
    public final int accentPrimaryArgb;
    public final int accentSecondaryArgb;
    public final boolean scanlines;
    public final boolean cyberBrackets;
    public final String badgeTag;

    UiTheme(
        String key, String displayName, String colorCode, int defaultTextRgb,
        int panelBgArgb, int accentPrimaryArgb, int accentSecondaryArgb,
        boolean scanlines, boolean cyberBrackets, String badgeTag
    ) {
        this.key = key;
        this.displayName = displayName;
        this.colorCode = colorCode;
        this.defaultTextRgb = defaultTextRgb;
        this.panelBgArgb = panelBgArgb;
        this.accentPrimaryArgb = accentPrimaryArgb;
        this.accentSecondaryArgb = accentSecondaryArgb;
        this.scanlines = scanlines;
        this.cyberBrackets = cyberBrackets;
        this.badgeTag = badgeTag;
    }

    public UiTheme next() {
        return VALUES[(this.ordinal() + 1) % VALUES.length];
    }

    public static UiTheme fromKey(String raw) {
        if (raw == null || raw.isBlank()) return VRCHAT;
        String norm = raw.trim().toLowerCase(Locale.ROOT);
        for (UiTheme t : VALUES) {
            if (t.key.equals(norm)) return t;
        }
        return VRCHAT;
    }
}
