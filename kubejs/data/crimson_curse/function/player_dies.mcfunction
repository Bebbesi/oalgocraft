execute store result score Player_Death ID run scoreboard players get @s ID
scoreboard players reset @s
scoreboard players operation @s ID = Player_Death ID
execute if score Book_On_Death Book matches 0 run scoreboard players set @s Book 6
scoreboard players set @s CC_Player_Death 0
# [oalgocraft] clear attribute-tracking tags on death (attributes reset on respawn)
execute if entity @s[tag=oalgo_claw_axe_active] run tag @s remove oalgo_claw_axe_active
execute if entity @s[tag=oalgo_wound_stasis_active] run tag @s remove oalgo_wound_stasis_active
