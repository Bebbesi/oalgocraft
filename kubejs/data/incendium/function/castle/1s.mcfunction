# from: clocks/2s
# slow loop

execute as @e[type=#incendium:castle_spawned,tag=in.timed_death] run scoreboard players add @s in.timer 1

execute as @e[type=#incendium:castle_spawned,tag=in.retreat,scores={in.timer=10..}] run kill @s

execute if score $castle.AI in.state matches 1.. as @e[type=piglin_brute,tag=in.castle,tag=in.active] run tag @s remove in.active
