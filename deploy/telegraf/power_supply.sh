#!/bin/sh
# AC 接続とバッテリーの状態を InfluxDB line protocol で出力する (telegraf inputs.exec)。
# エネルギー・電力は sysfs の単位 (µWh / µW) のまま整数で出す。
base="${HOST_SYS:-/sys}/class/power_supply"

read_int() { v=$(cat "$1" 2>/dev/null) && [ -n "$v" ] && echo "$v" || echo ""; }

ac=$(read_int "$base/AC/online")
fields=""
add() { [ -n "$2" ] && fields="${fields:+$fields,}$1=$2i"; }
add ac_online "$ac"
add battery_capacity "$(read_int "$base/BAT0/capacity")"
add energy_now_uwh "$(read_int "$base/BAT0/energy_now")"
add energy_full_uwh "$(read_int "$base/BAT0/energy_full")"
add energy_full_design_uwh "$(read_int "$base/BAT0/energy_full_design")"
add power_now_uw "$(read_int "$base/BAT0/power_now")"
add cycle_count "$(read_int "$base/BAT0/cycle_count")"
status=$(cat "$base/BAT0/status" 2>/dev/null | tr -d ' ')
[ -n "$status" ] && fields="${fields:+$fields,}battery_status=\"$status\""

[ -n "$fields" ] && echo "power_supply $fields"
exit 0
