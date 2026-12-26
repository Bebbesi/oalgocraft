# Deployer (`deployer`) — MC 26.4 / NeoForge 26.4.0.32-beta / Vulkan Port

- **Mod ID**: `deployer`
- **Version**: `1.4.0-mc26.4` (upstream `1.4.0`, 259 Java files)
- **Target Stack**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Create `6.0.11` (`Create-Suite-26.4.jar`), JEI `32.4.0.8`, Jade `26.4.1`, Registrate `1.6.0`, Java `25` (`--release 25`, class major `69`), native Vulkan + SDL3
- **Output JAR**: `out/jars/deployer-1.4.0-mc26.4.jar`
- **Size**: `938,865` bytes
- **Classes**: `332` (`majors: [69]`)
- **SHA-256**: `62AA52ED646C7ACAE9F987F4BF4DAB76F6A452BDC08F2FDFCDEE16C3CF18FCBE`

## Verification (`toolchain/verify_jar.py`)

- Bytecode / metadata / Vulkan / JSON / recipe / advancement / worldgen check: **`[PASS] deployer-1.4.0-mc26.4.jar: 332 classes, max_major=69, errors=0, warnings=0`**
- `check_jar_links.py`: **0 non-`deployer` link errors** across MC 26.4 / NeoForge 26.4.0.32-beta / Create 6.0.11 / JEI 32.4.0.8 / Jade 26.4.1 / Registrate 1.6.0.

## CRITICAL Integration Warning: Collision with `Create-Suite-26.4.jar`

`C:\oalgo_v3_test\game\mods\Create-Suite-26.4.jar` already bundles an **older, stripped 118-class subset** of `net/liukrast/deployer/` and references `deployer.mixins.json` on line 97 of `Create-Suite-26.4.jar/META-INF/neoforge.mods.toml` (with **no** `[[mods]]` entry for `modId="deployer"`):
- `Create-Suite-26.4.jar` is missing `DeployerRegistries.STOCK_INVENTORY`, `DeployerPackets.{DRAW_CONNECTION,LINK_SETUP,REQUESTER_EXTRA_DATA_C2S,REQUESTER_EXTRA_DATA_S2C,REQUESTER_REQUEST_DATA,GENERIC_ORDER_REQUEST,LOGISTICS_STOCK_GENERIC_REQUEST}`, `ClientRegisterHelpers`, `Constants.id(String, Object...)`, `AbstractPanelBehaviour.canConnectToBlock`, `PanelRequestHelper.perform`, `StockConnection.of`, `FPCExtension.deployer${get,set}DrawnPath`, `PanelUpdateQueue.registerLink`, `AbstractPanelSupportBehaviour.canConnectToLinks`, and all of `net.liukrast.{compat,constants}.*`.
- Because `check_jar_links.py` resolves `net/liukrast/deployer/*` against `Create-Suite-26.4.jar` first, **all 60** reported `no field`/`no method` messages in `check_jar_links.py` are strictly self-references to newer `deployer 1.4.0` members present in this JAR but missing from `Create-Suite-26.4.jar`'s old 118-class copy.
- **Do NOT drop both unpatched `Create-Suite-26.4.jar` and `deployer-1.4.0-mc26.4.jar` into the same `mods/` folder** (duplicate `deployer.mixins.json` and shadowed `net.liukrast.deployer.*` split packages). Either strip the 118 old `net/liukrast/deployer/` classes + line 97 `deployer.mixins.json` from `Create-Suite-26.4.jar` when deploying `deployer-1.4.0-mc26.4.jar`, or hold `deployer-1.4.0-mc26.4.jar` out of Gate 3 until `Create-Suite-26.4.jar` is updated.

## Optional Dependencies

- `sable` and `fluidlogistics` are not present in MC 26.4 (`Create-Suite-26.4.jar` only ships `sable-companion`). Their optional impl classes (`SableSubLevels`, `FluidLogisticsGauges`, `compat.sable.SubLevelAssemblyHelperMixin`) were removed and `SableCompat` / `FluidLogisticsCompat` cleanly return no-op defaults.
- `cmpackagecouriers` mixin (`CardboardPlaneMixin`) uses `@Mixin(targets = ..., remap = false)` and is guarded by `DeployerMixinPlugin`.
- `compat_manager` and `constants_manager` (previously tiny nested JiJ JARs in 1.21.1) are ported to MC 26.4 / Java 25 and bundled directly under `net.liukrast.compat.*` and `net.liukrast.constants.*` (without a duplicate `@Mod("compat_manager")` entry).
