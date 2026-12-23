#!/bin/sh
# Installs Pusab (by Flat-it, http://flat-it.com/), the font of the overlay's "gd" preset, for the current user.
# It is downloaded rather than committed: it is not this project's to redistribute.
set -eu
url=https://github.com/captchuser/gd-or-pusab-font/raw/32a389a822a9c11a1ae90bf02144d704b017b19b/PUSAB___.otf
sum=80d931d2b87c7603e5171275a3575151978a7f409b931f81edaecad8126b8a08
dir=${XDG_DATA_HOME:-$HOME/.local/share}/fonts
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
curl -fsSL -o "$tmp" "$url"
echo "$sum  $tmp" | sha256sum -c - >/dev/null || { echo "checksum mismatch, nothing installed" >&2; exit 1; }
mkdir -p "$dir"
install -m 644 "$tmp" "$dir/Pusab.otf"
fc-cache -f "$dir"
echo "installed $dir/Pusab.otf; restart OBS"
