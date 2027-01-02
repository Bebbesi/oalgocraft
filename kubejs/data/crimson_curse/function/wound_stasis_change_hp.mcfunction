execute if entity @s[tag=oalgo_wound_stasis_active] run attribute @s max_health modifier remove wound_stasis
execute store result score @s Wound_Stasis_h run data get entity @s Health
execute store result score @s Wound_Stasis_H run attribute @s max_health get
execute store result storage crimson_curse:wound_stasis x int 1 run scoreboard players operation @s Wound_Stasis_h -= @s Wound_Stasis_H
function crimson_curse:wound_stasis_change_hp0 with storage crimson_curse:wound_stasis
execute if entity @s[tag=!oalgo_wound_stasis_active] run tag @s add oalgo_wound_stasis_active
