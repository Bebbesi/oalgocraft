package com.seibel.distanthorizons.core.config;

import com.seibel.distanthorizons.api.enums.worldGeneration.EDhApiGeneratorPlan;
import com.seibel.distanthorizons.core.config.types.ConfigEntry;

public class Config {
    public static class Common {
        public static class WorldGenerator {
            public static ConfigEntry<EDhApiGeneratorPlan> generatorPlan;
        }
    }

    public static class Server {
        public static ConfigEntry<Integer> maxGenerationRequestDistance;
        public static ConfigEntry<Integer> generationRequestRateLimit;
        public static ConfigEntry<Boolean> enableRealTimeUpdates;
        public static ConfigEntry<Integer> realTimeUpdateDistanceRadiusInChunks;
        public static ConfigEntry<Boolean> synchronizeOnLoad;
        public static ConfigEntry<Integer> maxSyncOnLoadRequestDistance;
        public static ConfigEntry<Integer> syncOnLoadRateLimit;
        public static ConfigEntry<Integer> playerBandwidthLimit;
    }
}
