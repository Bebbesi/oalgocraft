# from: clocks/main (called once)
# @s: entity

tag @s add in.checked

#> Holy Wrath Arrow

#> Inferno
# old altars
execute if entity @s[type=armor_stand,tag=altar] run function incendium:hovering_inferno/altar/summon

# summoning
execute unless score $disabled in.inferno matches 1 unless score $running in.inferno matches 1 if entity @s[type=item,nbt={Item:{id:"minecraft:nether_star"}}] if entity @e[type=marker,tag=in.altar,distance=..4] run function incendium:hovering_inferno/summon

execute if score $disabled in.inferno matches 1 if entity @s[type=item,nbt={Item:{id:"minecraft:nether_star"}}] if entity @e[type=marker,tag=in.altar,distance=..3] run function incendium:hovering_inferno/messages/summon_disabled

execute if score $disabled in.inferno matches 0 if score $running in.inferno matches 1 if entity @s[type=item,nbt={Item:{id:"minecraft:nether_star"}}] if entity @e[type=marker,tag=in.altar,distance=..3] run function incendium:hovering_inferno/messages/inferno_already_running


#> Castle
# elytra
execute if entity @s[type=item,nbt={Item:{components:{"minecraft:custom_data":{incendium:{item:'paratrooper_wings'}}}}}] run kill @s

# powder
execute if entity @s[type=item,nbt={Item:{components:{"minecraft:custom_data":{incendium:{item:"unstable_powder"}}}}}] run function incendium:item/unstable_powder/init

# alchemist
execute if entity @s[type=splash_potion,tag=in.alchemist_potion] run data modify entity @s NoGravity set value 0b

# randomize
execute if entity @s[type=armor_stand,tag=randomize] run loot replace entity @s armor.head loot incendium:castle/stand/armor
execute if entity @s[type=armor_stand,tag=randomize,tag=!in.randomized] run tag @s add in.randomized
execute if entity @s[tag=randomize] run tag @s remove randomize

execute if entity @s[type=armor_stand,tag=castle_detector] run summon marker ~ ~ ~ {Tags:["in.castle", "in.castle_detector"]}
execute if entity @s[type=armor_stand,tag=castle_detector] run kill @s

# vampire_or_sacrifice
execute if entity @s[type=minecraft:armor_stand,tag=sword] run loot replace entity @s weapon.mainhand loot incendium:artifact/scarlet_or_sacrifice

# vampire_or_sacrifice
execute if entity @s[type=minecraft:armor_stand,tag=in.sword] run loot replace entity @s weapon.mainhand loot incendium:artifact/scarlet_or_sacrifice


# Quartz Tower Ghastling init
execute if entity @s[type=marker,tag=in.tower_ghastling] run function incendium:entity/baby_ghast/pre_init
