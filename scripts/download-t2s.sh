#!/usr/bin/env bash
# Fetch the selected encrypted artifact and verify it before exporting to Downloads.
set -euo pipefail
umask 077
run=${1:?Supply the GitHub Actions run ID}
attempt=${2:-1}
[[ $run =~ ^[0-9]+$ && $attempt =~ ^[0-9]+$ ]] || exit 2
key="$HOME/.config/t2s/recovery-download.key"
dest="$HOME/storage/downloads"
name="TWRP-SM-G996B-JHZA6-Startup-Test-$run-$attempt.img"
if [[ ${3:-} == R3 ]]; then
    name="TWRP-SM-G996B-JHZA6-R3-v3-EXPERIMENTAL-$run-$attempt.img"
fi
[[ -f "$key" && -d "$dest" ]] || { echo "Missing local private key or Downloads directory" >&2; exit 1; }
dir=$(mktemp -d "$HOME/.config/t2s/download.XXXXXXXX")
trap 'rm -f -- "$dir/recovery.img.cms" "$dir/recovery.img.sha256" "$dir/recovery.img"; rmdir "$dir"' EXIT
cd "$dir"
gh run download "$run" -R faizsurprise/Action-TWRP-Build -n "t2s-encrypted-$run-$attempt"
[[ $(wc -l < recovery.img.sha256) == 1 ]]
grep -Exq '[0-9a-f]{64}  recovery\.img' recovery.img.sha256
openssl cms -decrypt -binary -inform DER -in recovery.img.cms -inkey "$key" -out recovery.img
sha256sum --check --strict recovery.img.sha256
[[ $(wc -c < recovery.img) -le 67108864 ]]
if [[ -e "$dest/$name" ]]; then
    cmp recovery.img "$dest/$name"
else
    cp recovery.img "$dest/$name"
    cmp recovery.img "$dest/$name"
fi
(cd "$dest" && sha256sum "$name" > "$name.sha256" && sha256sum -c "$name.sha256")
echo "$dest/$name"
