# from: clocks/1s
# @s: player tick

## Castle things
# tag entities nearby
execute if score $castle.AI in.state matches 1.. as @e[type=piglin_brute,tag=in.activate_far,tag=in.castle,tag=!in.active,distance=..90] run tag @s add in.active

execute if score $castle.AI in.state matches 1.. as @e[type=piglin_brute,tag=in.activate_mid,tag=in.castle,tag=!in.active,distance=..32] run tag @s add in.active

execute if score $castle.AI in.state matches 1.. as @e[type=piglin_brute,tag=in.activate_near,tag=in.castle,tag=!in.active,distance=..25] run tag @s add in.active

## Spirits
scoreboard players set $chain_kill in.dummy 0
execute if entity @s[predicate=incendium:biome/has/spirit,predicate=incendium:wearing/chainmail] if entity @e[type=vex,tag=in.spirit,distance=..10] store success score $chain_kill in.dummy run kill @e[type=vex,tag=in.spirit,distance=..10]
execute if score $chain_kill in.dummy matches 1.. run advancement grant @s only incendium:withered_forest/chain_armor

## pillory
# need 2 contexts
# Preserve @s = player so head_self fill_player_head uses player profile
execute if entity @e[type=armor_stand,tag=in.pillory,distance=..30] run loot replace entity @e[type=armor_stand,tag=in.pillory,distance=..30] armor.head loot incendium:castle/base/head_self
execute as @e[type=armor_stand,tag=in.pillory,distance=..30] run tag @s remove in.pillory

## infernal wings
execute if entity @s[predicate=incendium:wearing/infernal_feather] run item modify entity @s armor.chest incendium:infernal_wings/upgrade

function incendium:player/advancements/1s
