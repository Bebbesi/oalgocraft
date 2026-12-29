# Create Control

`/control_create` opens a screen that lists every loaded Create machine (Create and its addons): what it is, who placed
it, where it is, how much stress it uses and how much server tick time it costs. NeoForge 26.4, needed on the server and
on the client.

## Who may do what

| | Everybody | Admins |
|---|---|---|
| Open the screen, search, filter, sort | yes | yes |
| See coordinates | own machines only | all |
| Delete machines, teleport to them | no | yes |

Admins are found by **player name**, never by UUID: `Bebbesii`, `Kaira666`, `NEKO_SENPAI_`. The match is exact, upper and
lower case count. The server checks the name again on every action, so a changed client gains nothing. On a server with
`online-mode=false` anyone can join under any name, so there the names are only as safe as the login in front of them.

The list and the coordinate rule are in `config/create_control-local.toml` on the server (`admins`,
`showPositionsToEveryone`).

## What the numbers mean

- **Server use** is measured, not estimated: the time the server thread spends in the machine's tick, averaged over the
  last 2 seconds. It is only measured while somebody has the screen open. The server lags when all ticks together take
  more than 50 ms.
- The time a machine costs elsewhere (chunk saving, network packets, dropped items, the player's FPS) is not included.
- A belt is one row with the cost of all its segments. A train is one row with the cost of its
  carriages; its navigation runs on the thread of Create Threaded Trains and is not included.
- Machines on an Aeronautics ship are listed with the position of the ship.
- Only loaded machines are listed. Unloaded ones cost nothing.
- **Placed by** is recorded from the moment this mod is installed. For older machines the name is only known when Create
  itself had stored it, otherwise the screen says "Unknown".

## Deleting

"Drops: on" removes the machine as if a player broke it, "off" destroys the block and its content. Moving structures and trains are always destroyed with
everything on them. Every deletion is written to the server log with the admin, the machine, its owner and its position.

## Falling below the bedrock

A player who falls below the lowest bedrock on a Create machine is moved up to Y 312 together with the machine, everything
connected to it and everybody on board. X and Z stay the same. It works for the ships of Create Aeronautics (Sable, optional)
and for contraptions that move freely, such as on a minecart, in every dimension with a bedrock floor.

- A ship that hits something on the way down can be thrown far away. Who was on it in the last 15 seconds is still rescued
  together with it, unless other players are on board: then the ship stays with them.
- For 30 seconds falling does not hurt a rescued player, and a player who ends up inside the ground is put on the surface.
- A machine without lift falls again. Over the same hole that repeats until somebody closes the hole or powers the machine.
- `rescueFromVoid` and `rescueHeight` in the config turn it off or change the height.

## Build

`gradle :jar :test` with Java 25 gives `build/libs/create-control-1.0.0-mc26.4.jar`. Create for 26.4 is on no Maven, so
`src/createStubs` declares the few members of Create and Sable this mod uses. After a Create update, compare them with the new jar (`javap`).
