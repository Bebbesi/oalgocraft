##V1.4.3_

execute if score Second Mass matches 11 unless score @s Second_Timer matches -2147483648..2147483647 run function crimson_curse:mob_setup
execute if entity @p[distance=..16] run function crimson_curse:crimsonified_skeleton_hurt_sound
execute if score @s Second_Timer = Second Mass run function crimson_curse:crimsonified_skeleton_second
execute as @s[tag=Decayed_Indicator] run function crimson_curse:decayed_passive
execute if score @s Bloodlink_Power matches 1..2147483647 as @e[type=#arrows,distance=..3] run scoreboard players set @s Bloodlink_Power 1
#execute at @s as @e[type=#arrows,distance=..2,tag=!Tagged_Arrow] at @s run function crimson_curse:crimsonified_skeleton_shoot
execute if block ~ ~ ~ water run function crimson_curse:swim_slow
