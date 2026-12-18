#!/usr/bin/env bash
# Run under: dbus-run-session -- bash tests/test_upgrade.sh V1_DIRECTORY
set -euo pipefail
src=$(cd -- "$(dirname -- "$0")/.." && pwd)
previous=${1:?unpacked older installation package required}
d=$(mktemp -d "$TMPDIR/whisper-upgrade-test.XXXXXX")
export XDG_CONFIG_HOME="$d/config" XDG_STATE_HOME="$d/state" XDG_DATA_HOME="$d/data"
export GSETTINGS_BACKEND=keyfile GIO_USE_VFS=local
/usr/bin/python3 "$previous/setup.py" install
app_dir="$XDG_DATA_HOME/whisper-tray"
backup="$XDG_STATE_HOME/whisper-tray/backup-before-1.0.0"
/usr/bin/python3 "$app_dir/setup.py" autostart-on
/usr/bin/python3 "$app_dir/setup.py" hotkey-on
mkdir -p "$XDG_CONFIG_HOME/whisper-tray" "$d/transcripts"
printf '[whisper]\nsource = @input\noutput = %s/transcripts\n' "$d" >"$XDG_CONFIG_HOME/whisper-tray/config.ini"
printf 'Erhaltene Testdatei\n' >"$d/transcripts/20261218-100000.txt"
base=org.gnome.settings-daemon.plugins.media-keys
keys=$(gsettings get "$base" custom-keybindings)
sha256sum "$XDG_CONFIG_HOME/whisper-tray/config.ini" "$XDG_CONFIG_HOME/autostart/de.olaf.WhisperTray.desktop" "$XDG_DATA_HOME/applications/de.olaf.WhisperTray.desktop" "$d/transcripts/20261218-100000.txt" >"$d/untouched.sha256"
sha256sum "$app_dir/"{whisper_tray.py,whisper_live.py,setup.py,README.md,manifest.json} >"$d/v1.sha256"
/usr/bin/python3 "$src/upgrade.py" apply
cmp -- "$src/whisper_live.py" "$app_dir/whisper_live.py"
cmp -- "$previous/whisper_tray.py" "$backup/whisper_tray.py"
[[ $(/usr/bin/python3 "$app_dir/setup.py" verify) == 'App: True; Starter: True; Autostart: True; Hotkey: True' ]]
[[ $(gsettings get "$base" custom-keybindings) == "$keys" ]]
sha256sum -c "$d/untouched.sha256"
/usr/bin/python3 "$backup/upgrade.py" rollback
cmp -- "$previous/whisper_live.py" "$app_dir/whisper_live.py"
sha256sum -c "$d/v1.sha256"
sha256sum -c "$d/untouched.sha256"
[[ $(gsettings get "$base" custom-keybindings) == "$keys" ]]
printf 'Isoliert geprüft: Upgrade, Rückweg und unberührte Benutzerdaten.\n'
