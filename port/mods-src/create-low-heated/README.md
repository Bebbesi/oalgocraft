# Create Low-Heated (burner only)

Adds the **Basic Burner**: a burner for Create that runs on coal instead of a Blaze. Minecraft 26.4, needed on the
server and on the client.

- **Recipe:** 3 Andesite Alloy in the shape of a bucket. Unlocked in Age 8 with the rest of Create.
- **Fuel:** everything a furnace burns, for the same time. It holds one stack.
- **Filling:** by hand, with hoppers and funnels, or with a Mechanical Arm. An empty hand takes the fuel out.
- **Lighting:** Flint and Steel or a Fire Charge. It keeps burning while it has fuel.
- **Heat:** the same as a Blaze Burner on normal fuel, for basin recipes and for steam engine boilers. It cannot
  superheat, so Blaze Burners and Blaze Cakes are still needed.

## Differences from the original

Based on [Create Low-Heated](https://github.com/zehmaria/createlowheated) by zeh (MIT, see `LICENSE`), at commit
`e513af3`. The block models are the original ones, the code is new. This is the original's `hotBurners` option without
the parts that change Create itself:

- No "low-heated" level or recipes, and passive heaters such as lava or campfires keep working.
- No boost from an Encased Fan and no Dispenser support.
- No config file. Fuels can be forbidden with the item tag `createlowheated:basic_burner_fuel_blacklist`.

## How it works

The block has the heat property of the Blaze Burner (`BlazeBurnerBlock.HEAT_LEVEL`), which is what basins look at, and is
registered in `BoilerHeater.REGISTRY` for boilers. No mixins are needed. Create for 26.4 is on no Maven, so the members
used are declared as stubs in `src/createStubs`; they are not in the jar.
