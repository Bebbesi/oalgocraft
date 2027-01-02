##V1.4.3.1_

execute store result score @s Hurt_Time run data get entity @s HurtTime
execute if score @s Hurt_Time matches 9 run function crimson_curse:wound_stasis_change_hp
execute if score @s Wound_Stasis matches 1 if entity @s[tag=oalgo_wound_stasis_active] run attribute @s max_health modifier remove wound_stasis
execute if score @s Wound_Stasis matches 1 if entity @s[tag=oalgo_wound_stasis_active] run tag @s remove oalgo_wound_stasis_active
scoreboard players remove @s Wound_Stasis 1
scoreboard players add @s Wound_Stasis_Par 1
execute if score @s Wound_Stasis_Par matches 3..2147483647 run function crimson_curse:wound_stasis_particle
