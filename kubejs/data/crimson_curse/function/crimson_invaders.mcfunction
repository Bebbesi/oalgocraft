##OALGO_CC_SUNBURN_FIX_V1
execute if entity @s[tag=Pyrobomber] run effect give @s fire_resistance infinite 0 true
execute if entity @s[tag=Napalmer] run effect give @s fire_resistance infinite 0 true
execute if entity @s[tag=Napalmer_Demon] run effect give @s fire_resistance infinite 0 true
execute if entity @s[tag=!Pyrobomber,tag=!Napalmer,tag=!Napalmer_Demon,tag=!Sunburn_FireRes_Cleared] run effect clear @s fire_resistance
execute if entity @s[tag=!Pyrobomber,tag=!Napalmer,tag=!Napalmer_Demon,tag=!Sunburn_FireRes_Cleared] run tag @s add Sunburn_FireRes_Cleared
function crimson_curse:crimson_invaders_spore
execute as @s[scores={Bloodlink_Power=1..2147483647}] run function crimson_curse:bloodlink_powered
