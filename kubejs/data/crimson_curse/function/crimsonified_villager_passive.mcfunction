execute if score Second Mass matches 12 unless score @s Second_Timer matches -2147483648..2147483647 run function crimson_curse:mob_setup
execute if entity @p[distance=..16] run function crimson_curse:crimsonified_villager_hurt_sound
execute if score @s Second_Timer = Second Mass run function crimson_curse:crimsonified_villager_second
execute on target if entity @s[tag=!Target] run tag @s add Target
execute as @n[tag=Target,distance=..1.8] run function crimson_curse:crimsonified_villager_attack
execute as @s[scores={Bloodlink_Power=1..2147483647}] run function crimson_curse:crimsonified_villager_bloodlink
execute on target if entity @s[tag=Target] run tag @s remove Target
execute as @s[tag=Decayed_Indicator] run function crimson_curse:decayed_passive
execute if block ~ ~ ~ water run function crimson_curse:swim_fast
