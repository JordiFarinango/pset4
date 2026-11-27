#!/usr/bin/env sh
set -eu

# Solo lecturas. Ejecutar en el host Linux del daemon local.
port=${PSET4_HTTP_PORT:-8085}
case "$port" in (*[!0-9]*|'') echo 'Puerto inválido' >&2; exit 2;; esac
[ "$port" -ge 1024 ] && [ "$port" -le 65535 ]
command -v ss >/dev/null
available=$(awk '$1=="MemAvailable:" { print $2 }' /proc/meminfo)
[ "${available:-0}" -ge 5242880 ] || { echo 'Se requieren 5 GiB de RAM disponible' >&2; exit 1; }
engine=$(docker info --format '{{.OSType}} {{.MemTotal}} {{.NCPU}}')
set -- $engine
[ "$1" = linux ] && [ "$2" -ge 4294967296 ] && [ "$3" -ge 4 ] ||
    { echo 'Docker Linux requiere 4 GiB y 4 CPU visibles' >&2; exit 1; }
free=$(df -Pk . | awk 'NR==2 { print $4 }')
[ "$free" -ge 10485760 ] || { echo 'Se requieren 10 GiB libres en el workspace' >&2; exit 1; }
listeners=$(ss -Hln "sport = :$port")
[ -z "$listeners" ] || { echo "Puerto $port ocupado" >&2; exit 1; }
printf 'Host disponible: %s KiB; motor: %s; puerto disponible: %s\n' "$available" "$engine" "$port"
