##V1.4.3.1_

execute if score Global Points matches 0..9 store result score @s Pod run random value 1..8
execute if score Global Points matches 10..99 store result score @s Pod run random value 2..9
execute if score Global Points matches 100..749 store result score @s Pod run random value 4..10
execute if score Global Points matches 750..1499 store result score @s Pod run random value 5..11
execute if score Global Points matches 1500..2147483647 store result score @s Pod run random value 6..12
execute unless score @s Pod matches -2147483648..2147483647 if score Global Points matches -2147483648..0 run tag @s add Reg_Mob
#1..6=normal
#7..9=crimsonified
#10..2147483647=decayed
execute if score @s Pod matches 1..6 if entity @s[tag=!Reg_Mob] run tag @s add Reg_Mob
execute if score @s Pod matches 7..9 if entity @s[tag=!Crimsonified] run tag @s add Crimsonified
execute if score @s Pod matches 10..2147483647 if entity @s[tag=!Decayed] run tag @s add Decayed
execute if score @s Pod matches 1..2147483647 run scoreboard players reset @s Pod
execute as @s[type=zombie] if entity @n[tag=Titan,distance=..50] run function crimson_curse:biome_mob0
