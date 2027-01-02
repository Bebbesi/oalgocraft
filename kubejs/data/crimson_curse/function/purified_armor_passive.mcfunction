##OALGO_TICK_PERF_V1
execute if score @s Purified_Armor matches 1..2147483647 run scoreboard players remove @s Purified_Armor 1
execute if score @s Purified_Armor matches 0 run function crimson_curse:purified_armor_active
execute if score @s CC_Damage_Taken matches 1.. run scoreboard players set @s CC_Damage_Taken 0
