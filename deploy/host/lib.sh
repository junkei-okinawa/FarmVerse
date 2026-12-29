# shellcheck shell=bash
# env ファイルを読み書きする関数 (install_stack.sh とテストが読み込む)。
# env ファイルは source しない (値を shell として解釈させないため)。

# get_value <file> <KEY>: 値を出力する。前後の引用符は外す
get_value() {
  local value
  value="$(sed -n "s/^$2=//p" "$1" | tail -n 1)"
  value="${value%\"}"; value="${value#\"}"
  value="${value%\'}"; value="${value#\'}"
  printf '%s' "$value"
}

# set_env_value <file> <KEY> <value>: KEY= の行を書き換える。値の記号はそのまま入る。
# 同じディレクトリの一時ファイルに書いてから置き換えるので、途中で失敗しても元のファイルは残る
set_env_value() {
  local file="$1" tmp
  tmp="$(mktemp "${file}.XXXXXX")"
  if ! { cp -p "$file" "$tmp" &&
         KEY="$2" VALUE="$3" awk 'index($0, ENVIRON["KEY"] "=") == 1 { print ENVIRON["KEY"] "=" ENVIRON["VALUE"]; next } { print }' "$file" > "$tmp"; }; then
    rm -f "$tmp"
    return 1
  fi
  mv "$tmp" "$file"
}

# append_missing_keys <file> <example>: 雛形に増えた項目を追記する (既存の値は変えない)。
# COMPOSE_PROFILES は、消すことに意味があるので追記しない (本番切替で stg から外す)
append_missing_keys() {
  local file="$1" example="$2" line key
  while IFS= read -r line; do
    key="${line%%=*}"
    [[ "$key" == COMPOSE_PROFILES ]] && continue
    if ! grep -q "^${key}=" "$file"; then
      printf '%s\n' "$line" >> "$file"
      echo "${file} に ${key} を追加しました"
    fi
  done < <(grep -E '^[A-Z_]+=' "$example")
}

# has_host_metrics <env_file>: host-metrics プロファイルが有効なら 0
has_host_metrics() {
  [[ ",$(get_value "$1" COMPOSE_PROFILES)," == *,host-metrics,* ]]
}

# write_delete_rules <rules.yaml> <出力先>: ルールを消す provisioning を書く。
# Grafana は、ファイルから外しただけではルールを消さない
write_delete_rules() {
  local uid
  {
    printf 'apiVersion: 1\n\ndeleteRules:\n'
    sed -n 's/^ *- uid: *//p' "$1" | while IFS= read -r uid; do
      printf '  - orgId: 1\n    uid: %s\n' "$uid"
    done
  } > "$2.tmp"
  mv "$2.tmp" "$2"
}
