# Linear Bearings Fix (`linearbearingsfix` 1.0.3)

- Output JAR: `linearbearingsfix-1.0.3-mc26.4.jar` (6975 bytes, 3 classes)
- SHA-256: `78eea977c33ca72485dde1d556420f9e768cb4164aa97bf04b9b0f13946441e6`

## Changes
- Built in multi-module Gradle project work/aero-cc-linear-pair/ with compileOnly project(":linearbearing") (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 --release 25)
- LinearBearingsFixMixinPlugin: FMLEnvironment.dist -> FMLEnvironment.getDist()
- Verified LinearBearing.<init>(IEventBus) retains exact 2 ClientModHandler addListener calls and 1 LinearBearingClient.registerClient call
- Updated linearbearingsfix.mixins.json: compatibilityLevel=JAVA_25
- Normalized pack.mcmeta and META-INF/neoforge.mods.toml
