##V1.4.3_

execute if score Second Mass matches 6 run function crimson_curse:player_setup
execute if score @s Swing matches 1 run scoreboard players set @s Swing 0

    ##ITEMS

##Bloodlink Marker
execute if score @s Bloodlink_Marker matches 1..2147483647 run scoreboard players remove @s Bloodlink_Marker 1

##Purified Bow
execute if score @s Points matches 1..100 run scoreboard players remove @s Points 1
execute at @s[scores={Points=1}] run function crimson_curse:purified_bow_activate

##Purified Sword
execute if items entity @s weapon.mainhand netherite_sword[custom_data={"Purified_Sword":true}] run function crimson_curse:purified_sword_passive

##Purified Katana
execute if items entity @s weapon.mainhand netherite_sword[custom_data={"Purified_Katana":true}] run function crimson_curse:purified_katana_passive
execute if score @s Purified_Katana matches 9997..2147483647 run scoreboard players remove @s Purified_Katana 1
execute if score @s Purified_Katana matches 10000 run function crimson_curse:purified_katana_dash_stop

##Purified Rapier
execute if score @s Purified_Rapier_C matches 1..60 if items entity @s weapon.mainhand netherite_sword[custom_data={"Purified_Rapier":true}] run function crimson_curse:purified_rapier_passive

##Purified Broadsword
execute if items entity @s weapon.mainhand netherite_sword[custom_data={"Purified_Broadsword":true}] run function crimson_curse:purified_broadsword_passive

##Purified Axe
execute if items entity @s weapon.mainhand netherite_axe[custom_data={"Purified_Axe":true}] run function crimson_curse:purified_axe_passive
execute as @s[scores={Evolve=50..55}] run function crimson_curse:purified_axe_dash_stop
execute if score @s Evolve matches 1..2147483647 run scoreboard players remove @s Evolve 1
execute at @s[scores={Evolve=1}] run function crimson_curse:purified_axe_recharge

##Purified Scythe
execute if score @s Purified_Scythe matches 1..11 if items entity @s weapon.mainhand netherite_hoe[custom_data={"Purified_Scythe":true}] run function crimson_curse:purified_scythe_stop_anim
execute if score @s Bloodlink_Power matches 1..2147483647 run scoreboard players remove @s Bloodlink_Power 1

##Purified Shovel
execute if score @s Transform_Timer matches 1..2147483647 run scoreboard players remove @s Transform_Timer 1
execute as @s[scores={Transform_Timer=1}] run function crimson_curse:purified_shovel_recharge

##Purified Mace
execute if items entity @s weapon.mainhand mace[custom_data={"Purified_Mace":true}] run function crimson_curse:purified_mace_passive

##Claw Dagger
execute if score @s Hurt_Sound matches 1..2147483647 run scoreboard players remove @s Hurt_Sound 1

##Claw Axe
# [oalgocraft] track active claw_axe_boost via tag to prevent 20/s modifier-remove exception storm
execute if entity @s[tag=oalgo_claw_axe_active] run attribute @s attack_damage modifier remove claw_axe_boost
execute if entity @s[tag=oalgo_claw_axe_active] run tag @s remove oalgo_claw_axe_active
execute if items entity @s weapon.mainhand stone_axe[custom_data={"Claw_Axe":true}] run function crimson_curse:claw_axe_change_hp
execute if items entity @s weapon.mainhand stone_axe[custom_data={"Claw_Axe":true}] run tag @s add oalgo_claw_axe_active

##Manger Spear
execute as @s[scores={Ambient_Sound=1..2147483647}] run function crimson_curse:mangler_spear

##Purified Shield
execute if items entity @s weapon.* shield[custom_data={"Purified_Shield":true}] run function crimson_curse:purified_shield_passive

##Purified armor
execute if items entity @s armor.head netherite_helmet[custom_data={"Purified_Helmet":true}] if items entity @s armor.chest netherite_chestplate[custom_data={"Purified_Chestplate":true}] if items entity @s armor.legs netherite_leggings[custom_data={"Purified_Leggings":true}] if items entity @s armor.feet netherite_boots[custom_data={"Purified_Boots":true}] run function crimson_curse:purified_armor_passive
