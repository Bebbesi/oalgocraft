####
# Summon helper marker
#  Checks if a helper exists
#   if it doesn't makes a new one
#  Called on `/reload` and every 7s
###

# [oalgocraft] zero-exception helper marker count & respawn
scoreboard players set $count in.dummy 0
execute as @e[type=marker,tag=in.helper_entity] run scoreboard players add $count in.dummy 1

execute unless score $count in.dummy matches 1 as @e[type=marker,tag=in.helper_entity] run kill @s
execute unless score $count in.dummy matches 1 in minecraft:overworld run summon marker 0.0 0.0 0.0 {Tags:["in.helper_entity", "smithed.entity"]}
execute unless score $count in.dummy matches 1 in minecraft:overworld as @e[type=marker,tag=in.helper_entity] run tp @s 0.0 0.0 0.0
