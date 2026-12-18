#!/usr/bin/env bash
# Run under: xvfb-run -a dbus-run-session -- bash tests/test_isolated.sh LONG_SAMPLE.flac
set -euo pipefail
tests=$(cd -- "$(dirname -- "$0")" && pwd)
src=$(cd -- "$tests/.." && pwd)
sample=${1:?German sample with early and late speech markers required}
endpoint=${WHISPER_TEST_ENDPOINT:?Specify an authorized Whisper test endpoint}
model=${WHISPER_TEST_MODEL:?Specify its served model ID}
d=$(mktemp -d "$TMPDIR/whisper-test.XXXXXX")
echo "Testumgebung: $d"
export XDG_RUNTIME_DIR="$d/run" PIPEWIRE_RUNTIME_DIR="$d/run" PULSE_SERVER="unix:$d/run/pulse/native"
export XDG_CONFIG_HOME="$d/config" XDG_STATE_HOME="$d/state" XDG_DATA_HOME="$d/data"
export PULSE_CLIENTCONFIG=/dev/null GSETTINGS_BACKEND=keyfile GDK_BACKEND=x11 NO_AT_BRIDGE=1 GIO_USE_VFS=local
unset PIPEWIRE_REMOTE PIPEWIRE_CONFIG_DIR WIREPLUMBER_CONFIG_DIR PULSE_RUNTIME_PATH WAYLAND_DISPLAY GTK_USE_PORTAL
mkdir -m 700 -p "$XDG_RUNTIME_DIR" "$XDG_CONFIG_HOME/whisper-tray"
pids=()
cleanup() {
    if (( ${#pids[@]} )); then
        kill "${pids[@]}" 2>/dev/null || :
        for pid in "${pids[@]}"; do wait "$pid" 2>/dev/null || :; done
    fi
}
trap cleanup EXIT
trap 'printf "Fehler in Zeile %s\n" "$LINENO" >&2; for log in "$d"/*.log; do printf "%s\n" "--- $log"; rg -v '^Cookie:' "$log" || :; done' ERR

/usr/bin/python3 "$src/setup.py" install
installed="$XDG_DATA_HOME/whisper-tray/setup.py"
app=(/usr/bin/python3 "$XDG_DATA_HOME/whisper-tray/whisper_tray.py")
base=org.gnome.settings-daemon.plugins.media-keys
existing="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/custom0/"
gsettings set "$base" custom-keybindings "['$existing']"
gsettings set "$base.custom-keybinding:$existing" binding '<Control><Alt>t'
/usr/bin/python3 "$installed" autostart-on
desktop-file-validate "$XDG_CONFIG_HOME/autostart/de.olaf.WhisperTray.desktop"
/usr/bin/python3 "$installed" hotkey-on
/usr/bin/python3 "$installed" verify | tee "$d/verify.log"
rg '^App: True; Starter: True; Autostart: True; Hotkey: True$' "$d/verify.log"
[[ $(gsettings get "$base.custom-keybinding:$existing" binding) == "'<Control><Alt>t'" ]]

pipewire >"$d/pipewire.log" 2>&1 & pids+=("$!")
for _ in {1..80}; do [[ -S "$PIPEWIRE_RUNTIME_DIR/pipewire-0" ]] && break; sleep 0.1; done
[[ -S "$PIPEWIRE_RUNTIME_DIR/pipewire-0" ]]
wireplumber -p policy >"$d/wireplumber.log" 2>&1 & pids+=("$!")
pipewire-pulse >"$d/pulse.log" 2>&1 & pids+=("$!")
for _ in {1..80}; do pactl info >"$d/pactl.log" 2>/dev/null && break; sleep 0.1; done
rg -F "$PULSE_SERVER" "$d/pactl.log"
pactl load-module module-null-sink sink_name=whisper_test >/dev/null
pactl set-default-sink whisper_test
[[ $(pactl get-default-sink) == whisper_test ]]
pactl list short sources
ffmpeg -hide_banner -loglevel error -i "$sample" -ar 48000 "$d/speech.wav"
ffmpeg -hide_banner -loglevel error -i "$sample" -t 3 -ar 48000 "$d/short.wav"

cat_config() {
    /usr/bin/python3 -c 'import configparser,sys; from pathlib import Path; p=configparser.ConfigParser(interpolation=None); p["whisper"]={"output":sys.argv[2], "url":sys.argv[3], "model":sys.argv[4]}; f=Path(sys.argv[1]); f.parent.mkdir(parents=True,exist_ok=True); handle=f.open("w",encoding="utf-8"); p.write(handle); handle.close()' "$XDG_CONFIG_HOME/whisper-tray/config.ini" "$d/transcripts" "$1" "$model"
}
cat_config "$endpoint"
"${app[@]}" >"$d/app.log" 2>&1 & pids+=("$!")
for _ in {1..80}; do
    gdbus introspect --session --dest de.olaf.WhisperTray --object-path /de/olaf/WhisperTray >/dev/null 2>&1 && break
    sleep 0.1
done
gdbus introspect --session --dest de.olaf.WhisperTray --object-path /de/olaf/WhisperTray | rg 'org.gtk.Application'
"${app[@]}" --settings
for _ in {1..40}; do /usr/bin/python3 "$tests/test_x11_titles.py" | rg -q 'Whisper-Transkription.*Einstellungen' && break; sleep 0.1; done
/usr/bin/python3 "$tests/test_x11_titles.py" | rg 'Whisper-Transkription.*Einstellungen'

"${app[@]}" --status
for _ in {1..40}; do /usr/bin/python3 "$tests/test_x11_titles.py" | rg -q 'Whisper-Transkription.*Live-Status' && break; sleep 0.1; done
/usr/bin/python3 "$tests/test_x11_titles.py" | rg 'Whisper-Transkription.*Live-Status'

start_record() {
    "${app[@]}" --toggle
    for _ in {1..50}; do [[ -n $(pactl list short source-outputs) ]] && break; sleep 0.1; done
    [[ -n $(pactl list short source-outputs) ]]
}
wait_log() {
    for _ in {1..240}; do rg -q "$1" "$d/app.log" && return; sleep 0.2; done
    rg "$1" "$d/app.log"
}
start_record
files=("$d/transcripts/"*.txt)
[[ ${#files[@]} == 1 && -f ${files[0]} && ! -s ${files[0]} ]]
first=${files[0]}
identity=$(stat -c '%d:%i' -- "$first")
echo 'Ausgabedatei existiert vor der Wiedergabe und ist leer.'
tail -n +1 -f -- "$first" >"$d/follow.txt" & pids+=("$!")
paplay --device=whisper_test "$d/speech.wav" & play=$!; pids+=("$play")
wait_log 'Block 1 fertig:'
for _ in {1..50}; do rg -qi deutsch "$d/follow.txt" && break; sleep 0.1; done
rg -qi deutsch "$d/follow.txt"
[[ $(stat -c '%d:%i' -- "$first") == "$identity" ]]
kill -0 "$play"
[[ -n $(pactl list short source-outputs) ]]
echo 'Ein laufendes tail -f las Deutsch bereits während der Aufnahme.'
wait "$play"
unset 'pids[5]'
sleep 0.4
"${app[@]}" --toggle
wait_log 'Transkript gespeichert:'
[[ $(stat -c '%d:%i' -- "$first") == "$identity" ]]
for _ in {1..50}; do rg -qi bahnhof "$d/follow.txt" && break; sleep 0.1; done
rg -qi bahnhof "$d/follow.txt"
/usr/bin/python3 -c 'from pathlib import Path; import re,sys; root=Path(sys.argv[1]); files=list((root/"transcripts").glob("*.txt")); assert len(files)==1 and re.fullmatch(r"\d{8}-\d{6}\.txt", files[0].name), files; text=files[0].read_text().lower(); assert "deutsch" in text and "bahnhof" in text and text.index("deutsch")<text.index("bahnhof"), repr(text); print(files[0].name, repr(text), oct(files[0].stat().st_mode & 0o777)); assert not list((root/"state/whisper-tray/live").iterdir())' "$d"
cat_config 'http://127.0.0.1:1/v1/audio/transcriptions'
start_record
files=("$d/transcripts/"*.txt)
[[ ${#files[@]} == 2 ]]
second=${files[1]}
[[ -f $second && ! -s $second && $first != "$second" ]]
second_id=$(stat -c '%d:%i' -- "$second")
tail -n +1 -f -- "$second" >"$d/follow-retry.txt" & pids+=("$!")
paplay --device=whisper_test "$d/short.wav"
"${app[@]}" --toggle
wait_log 'Lokale Blöcke:'
[[ ! -s $second ]]
/usr/bin/python3 -c 'from pathlib import Path; import sys; p=Path(sys.argv[1]); f=list((p/"state/whisper-tray/live").glob("*/*.wav")); assert len(f)==1 and f[0].stat().st_size>100; assert len(list((p/"transcripts").glob("*.txt")))==2; print("Fehlerfall: WAV-Block und dieselbe leere Ausgabedatei erhalten.")' "$d"
cat_config "$endpoint"
"${app[@]}" --retry
for _ in {1..200}; do [[ $(rg -c '^Transkript gespeichert:' "$d/app.log") == 2 ]] && break; sleep 0.2; done
[[ $(rg -c '^Transkript gespeichert:' "$d/app.log") == 2 ]]
for _ in {1..50}; do rg -qi deutsch "$d/follow-retry.txt" && break; sleep 0.1; done
rg -qi deutsch "$d/follow-retry.txt"
[[ $(stat -c '%d:%i' -- "$second") == "$second_id" ]]
/usr/bin/python3 -c 'from pathlib import Path; import sys; p=Path(sys.argv[1]); files=sorted((p/"transcripts").glob("*.txt")); assert len(files)==2 and "deutsch" in files[-1].read_text().lower(); assert not list((p/"state/whisper-tray/live").iterdir()); print("Nach Wiederaufnahme liest dasselbe tail -f Deutsch; der Puffer ist leer.")' "$d"
"${app[@]}" --quit
wait "${pids[3]}"
/usr/bin/python3 "$installed" hotkey-off
/usr/bin/python3 "$installed" autostart-off
/usr/bin/python3 "$installed" uninstall
[[ $(gsettings get "$base" custom-keybindings) == "['$existing']" ]]
[[ ! -e $XDG_DATA_HOME/whisper-tray && ! -e $XDG_CONFIG_HOME/autostart/de.olaf.WhisperTray.desktop ]]
rg 'Block [0-9]+ fertig|Transkript gespeichert|Aufnahme nicht gestartet|Transkription unvollständig' "$d/app.log"
