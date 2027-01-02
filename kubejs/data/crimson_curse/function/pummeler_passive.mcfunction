execute if score Second Mass matches 4 unless score @s Second_Timer matches -2147483648..2147483647 run function crimson_curse:mob_setup
execute if entity @p[distance=..64] run function crimson_curse:pummeler_hurt_sound
execute if score @s Second_Timer = Second Mass run function crimson_curse:pummeler_second
execute if entity @n[type=item_display,tag=Pummeler] run tp @n[type=item_display,tag=Pummeler] ^ ^ ^0.0001 facing entity @s
effect give @s invisibility infinite 0 true
execute if entity @e[type=fireball,distance=..6] run scoreboard players add @s Mass 3
execute as @e[type=fireball,distance=..6] run kill @s
execute as @s[scores={Mass=1..2147483647}] if block ^ ^ ^1 air if block ^ ^ ^2 air if block ^ ^ ^3 air if block ^ ^ ^4 air if block ^ ^ ^5 air if block ^ ^ ^6 air if block ^ ^ ^7 air run function crimson_curse:pummeler_shoot
