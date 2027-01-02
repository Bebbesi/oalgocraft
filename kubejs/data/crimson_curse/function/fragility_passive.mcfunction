##V1.4.3.1_

execute store result score @s Hurt_Time run data get entity @s HurtTime
execute store result storage crimson_curse:fragility L int 1 run scoreboard players get @s Fragility
execute as @s if score @s Hurt_Time matches 9..10 unless score @s Fragility_C matches 1..5 run function crimson_curse:fragility_activate with storage crimson_curse:fragility
scoreboard players remove @s Fragility_T 1
execute if score @s Fragility_C matches 1..5 run scoreboard players remove @s Fragility_C 1
execute if score @s Fragility_T matches 0 run scoreboard players reset @s Fragility
scoreboard players add @s Fragility_Par 1
execute if score @s Fragility_Par matches 3..2147483647 run function crimson_curse:fragility_particle
