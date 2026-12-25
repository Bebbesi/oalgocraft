package com.oalgocraft.core.resources;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;

class TexturePathsTest {
    @Test
    void shortensOldPaths() {
        assertEquals("block/steel_panel", TexturePaths.withoutFolderAndEnding("textures/block/steel_panel.png"));
        assertEquals("gui/advancements", TexturePaths.withoutFolderAndEnding("textures/gui/advancements.png"));
    }

    @Test
    void keepsOtherPaths() {
        for (String path : new String[] {"gui/advancements/backgrounds/stone", "block/x.png", "textures/block/x",
                "textures/.png", ""}) {
            assertEquals(path, TexturePaths.withoutFolderAndEnding(path));
        }
    }
}
