package com.seibel.distanthorizons.core.config;

import com.seibel.distanthorizons.core.config.types.ConfigEntry;

public final class Config {
    public static final class Client {
        public static final class Advanced {
            public static final class Graphics {
                public static final class Culling {
                    public static ConfigEntry<Float> overdrawPrevention;
                }
            }
        }
    }
}
