# RatOS-Kalico interactive SSH welcome. Sourced by /etc/profile.
# Never write anything to SCP, SFTP or remote command stdout.
case $- in
    *i*) ;;
    *) return 0 ;;
esac
[ -n "${SSH_CONNECTION:-}" ] && [ -t 1 ] || return 0

ratos_kalico_ssh_banner() (
    version=$(awk -F= '$1=="RELEASE_VERSION" {print substr($0,index($0,"=")+1); exit}' /etc/ratos-kalico-build 2>/dev/null) || version=development
    if [ "${TERM:-dumb}" != dumb ] && [ -z "${NO_COLOR:-}" ]; then printf '\033[1;32m'; fi
    cat <<'RATOS_LOGO'

   ____       _    ___  ____
  |  _ \ __ _| |_ / _ \/ ___|
  | |_) / _` | __| | | \___ \
  |  _ < (_| | |_| |_| |___) |
  |_| \_\__,_|\__|\___/|____/

        K A L I C O
RATOS_LOGO
    if [ "${TERM:-dumb}" != dumb ] && [ -z "${NO_COLOR:-}" ]; then printf '\033[0m'; fi
    printf '  %s | %s | %s\n\n' "${version:-development}" "$(uname -m)" "$(hostname)"
)
ratos_kalico_ssh_banner
unset -f ratos_kalico_ssh_banner
