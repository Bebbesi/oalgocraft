# 1m
schedule function incendium:clocks/1m 60s replace
# [oalgocraft] idle short-circuit after reschedule
execute unless entity @a run return 0

advancement revoke @a through incendium:technical/root
