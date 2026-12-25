package com.oalgocraft.core.resources;

/** Minecraft now writes a texture as {@code stone}, where it used to be {@code textures/stone.png}. */
public final class TexturePaths {
    private static final String START = "textures/";
    private static final String END = ".png";

    private TexturePaths() {
    }

    /** Returns the new form of an old path, and any other path as it is. */
    public static String withoutFolderAndEnding(String path) {
        return path.startsWith(START) && path.endsWith(END) && path.length() > START.length() + END.length()
                ? path.substring(START.length(), path.length() - END.length())
                : path;
    }
}
