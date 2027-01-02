##V1.4.3_

##Mobs
execute as @n[type=wither_skeleton,tag=Origin,tag=Bloodlink_Sentry] run function crimson_curse:bloodlink_sentry_shoot
execute if entity @n[type=skeleton,tag=Origin,tag=Decayed_Skeleton] run function crimson_curse:decayed_skeleton_shoot
execute if entity @n[type=skeleton,tag=Origin,tag=Crimsonified_Skeleton] run function crimson_curse:crimsonified_skeleton_shoot

##Weapons
execute if entity @n[tag=Origin] if items entity @n[tag=Origin] weapon.* bow[custom_data={"Purified_Bow":true}] run function crimson_curse:purified_bow_arrow_type
execute if entity @n[tag=Origin] if items entity @n[tag=Origin] weapon.* crossbow[custom_data={"Purified_Crossbow":true}] run function crimson_curse:purified_crossbow_arrow_setup
execute if entity @n[tag=Origin] if items entity @n[tag=Origin] weapon.* bow[custom_data={"Metallic_Bow":true}] run function crimson_curse:metallic_bow_arrow_setup

##Enchantments
execute if entity @n[tag=Origin] if items entity @n[tag=Origin] weapon.* #crimson_curse:bows[enchantments~[{enchantments:"crimson_curse:acceleration"}]] at @s run function crimson_curse:acceleration_arrow_setup
execute if entity @n[tag=Origin] if items entity @n[tag=Origin] weapon.* #crimson_curse:bows[enchantments~[{enchantments:"crimson_curse:singularity"}]] at @s run function crimson_curse:singularity_arrow_setup
execute if entity @n[tag=Origin] if items entity @n[tag=Origin] weapon.* #crimson_curse:bows[enchantments~[{enchantments:"crimson_curse:snaring"}]] at @s run function crimson_curse:snaring_arrow_setup
execute if entity @n[tag=Origin] if items entity @n[tag=Origin] weapon.* #crimson_curse:bows[enchantments~[{enchantments:"crimson_curse:conductivity"}]] at @s run function crimson_curse:conductivity_arrow_setup

##DO NOT TOUCH THIS LINE OR ALL THING ARROW-RELATED WILL BREAK
execute as @s[tag=!Tagged_Arrow] run function crimson_curse:arrows_tagging_fail
