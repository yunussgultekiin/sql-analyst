#!/usr/bin/env bash
set -euo pipefail

readonly ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly RETAIL_DB_DIR="$ROOT_DIR/retail-db"
readonly ENV_FILE="$RETAIL_DB_DIR/.env"
readonly SEED_FILE="$RETAIL_DB_DIR/seed/retail.sql.gz"
readonly WAIT_TIMEOUT_SECONDS=600

usage() {
    cat <<EOF
Usage: ./retail-db.sh <command> [arguments]

Manage the simulated retail database (retail-db/, compose project sql-analyst-data).

Commands:
  up                 Start retail-db and wait until it is healthy (the seed loads on first start).
  down               Stop retail-db and keep its data volume.
  reset              Remove the data volume and reload the seed from retail-db/seed/retail.sql.gz.
  generate           Rebuild the seed and ER diagrams with the generator, then reset retail-db.
  psql [role] [...]  Open psql in retail-db as role (default: analyst); extra arguments go to psql.
                     Roles: analyst, nl2sql_agent, db_admin, superuser.
  help               Show this help.

Setup: cp retail-db/.env.example retail-db/.env && ./retail-db.sh up
EOF
}

fail() {
    echo "error: $*" >&2
    exit 1
}

require_env_file() {
    [[ -f "$ENV_FILE" ]] || fail "$ENV_FILE is missing; create it with: cp retail-db/.env.example retail-db/.env"
}

require_seed_file() {
    [[ -f "$SEED_FILE" ]] || fail "$SEED_FILE is missing; create it with: ./retail-db.sh generate"
}

env_value() {
    local key="$1"
    local value
    value="$(grep -E "^${key}=" "$ENV_FILE" | tail -n 1 | cut -d '=' -f 2-)"
    [[ -n "$value" ]] || fail "$key is not set in $ENV_FILE"
    printf '%s' "$value"
}

compose() {
    HOST_UID="$(id -u)" HOST_GID="$(id -g)" docker compose \
        --project-directory "$RETAIL_DB_DIR" \
        --file "$RETAIL_DB_DIR/docker-compose.yml" \
        --env-file "$ENV_FILE" \
        "$@"
}

command_up() {
    require_seed_file
    compose up --detach --wait --wait-timeout "$WAIT_TIMEOUT_SECONDS" retail-db
    echo "retail-db is healthy on 127.0.0.1:$(env_value RETAIL_DB_PORT), database $(env_value RETAIL_DB_NAME)"
}

command_down() {
    compose down
}

command_reset() {
    require_seed_file
    compose down --volumes
    command_up
}

remove_build_database() {
    compose --profile generate rm --stop --force build-db >/dev/null 2>&1 || true
}

command_generate() {
    trap remove_build_database EXIT
    compose --profile generate build generator
    compose --profile generate run --rm generator
    remove_build_database
    trap - EXIT
    command_reset
}

command_psql() {
    local role="${1:-analyst}"
    [[ $# -gt 0 ]] && shift
    case "$role" in
        analyst | nl2sql_agent | db_admin) ;;
        superuser) role="$(env_value RETAIL_DB_SUPERUSER)" ;;
        *) fail "unknown role '$role'; use analyst, nl2sql_agent, db_admin or superuser" ;;
    esac
    local tty_option=()
    [[ -t 0 && -t 1 ]] || tty_option=(--no-TTY)
    compose exec "${tty_option[@]}" retail-db psql --username "$role" --dbname "$(env_value RETAIL_DB_NAME)" "$@"
}

main() {
    local command="${1:-help}"
    [[ $# -gt 0 ]] && shift
    case "$command" in
        help | -h | --help) usage; return ;;
        up | down | reset | generate | psql) ;;
        *) usage >&2; fail "unknown command '$command'" ;;
    esac
    command -v docker >/dev/null 2>&1 || fail "docker is not installed or not on PATH"
    require_env_file
    "command_$command" "$@"
}

main "$@"