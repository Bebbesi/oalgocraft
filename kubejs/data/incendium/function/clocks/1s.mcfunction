# clock: 1s

schedule function incendium:clocks/1s 1s replace
# [oalgocraft] idle short-circuit after reschedule
execute unless entity @a run return 0

function incendium:castle/1s

execute as @a at @s run function incendium:player/1s

execute as @e[type=blaze,tag=in.dune_blaze] at @s run function incendium:entity/dune_blaze/1s

execute as @e[type=piglin,predicate=incendium:biome/toxic_heap] run effect give @s poison 10 1


execute as @e[type=vex,tag=in.spirit] run scoreboard players remove @s in.lifetime 1
execute as @e[type=slime,tag=in.toxic_slime] run scoreboard players remove @s in.lifetime 1
