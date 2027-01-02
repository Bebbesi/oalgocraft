# from: entity/mob/main
# @s: entity

execute if predicate incendium:tick/4 if entity @a[distance=..8,tag=in.castle_debug] run tellraw @a[distance=..8,tag=in.castle_debug] {"entity": "@s", "nbt": "Tags"}

# each set of entities are ticked every 4 ticks
#  but they are offset from each other

execute if entity @s[tag=in.NoAI] run data modify entity @s NoAI set value 0b
execute if entity @s[tag=in.NoAI] run tag @s remove in.NoAI

execute if entity @s[type=wandering_trader,tag=in.retreat_trader] run item replace entity @s weapon.mainhand with air 1
execute if entity @s[type=wandering_trader,tag=in.retreat_trader] run item replace entity @s weapon.offhand with air 1

execute if predicate incendium:tick/4 if entity @s[tag=in.archer, tag=in.active] run function incendium:castle/archer/main
execute if predicate incendium:tick/4 if entity @s[tag=in.paratrooper, tag=in.active] run function incendium:castle/paratrooper/main

execute if predicate incendium:tick/4 if entity @s[tag=in.pyro, tag=in.active] run function incendium:castle/pyro/main

execute if predicate incendium:tick/8 if entity @s[tag=in.alchemist, tag=in.active] run function incendium:castle/alchemist/main

execute if predicate incendium:tick/8 if entity @s[tag=in.blacksmith, tag=in.active] run function incendium:castle/blacksmith/main

execute if predicate incendium:tick/8 if entity @s[tag=in.knight, tag=in.active] run function incendium:castle/knight/main

execute if entity @s[tag=in.retreating] run function incendium:castle/utils/action/retreat/main
