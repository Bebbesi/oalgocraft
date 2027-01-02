execute if score Second Mass matches 10 unless score @s Second_Timer matches -2147483648..2147483647 run function crimson_curse:mob_setup
execute if entity @p[distance=..16] run function crimson_curse:crimsonified_husk_hurt_sound
execute if score @s Second_Timer = Second Mass run function crimson_curse:crimsonified_husk_second
execute if score @s Bloodlink_Power matches 1..2147483647 as @e[type=!#crimson_curse:nonliving,team=!Crimson_Invaders,team=!Admins,distance=..2.8] run effect give @s slowness 1 1 false
execute as @s[tag=Decayed_Indicator] run function crimson_curse:decayed_passive
execute if block ~ ~ ~ water run function crimson_curse:swim_fast
execute as @s[team=Crimson_Invaders] if score Second Mass matches 1 if block ~ ~ ~ water run data merge entity @s {InWaterTime:-1,ConversionTime:-1}
