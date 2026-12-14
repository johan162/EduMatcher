#!/usr/bin/env bash
# Render the handbook cover to PNG with headless Chrome.
#
#   render-cover.sh OUT.png VERSION "SUBTITLE" [EDITION] [EYEBROW] [TITLE_SUFFIX]
#
# The template is filled in (version, subtitle, the absolute fonts/ URL) and
# screenshotted at exactly A4 proportions: an 794 × 1123 CSS-pixel window
# (210 × 297 mm at 96 dpi) at device scale 2, so 1588 × 2246 pixels. The
# size is exact, so nothing needs trimming afterwards.
set -euo pipefail

out=$1 version=$2 subtitle=$3
edition=${4:-Handbook}
eyebrow=${5:-Practice · Real exams · Results}
title_suffix=${6:-Handbook}
here=$(cd "$(dirname "$0")" && pwd)

find_chrome() {
	local c
	for c in "${CHROME:-}" google-chrome google-chrome-stable chromium chromium-browser \
		"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"; do
		[[ -n $c ]] || continue
		if command -v "$c" >/dev/null 2>&1 || [[ -x $c ]]; then
			printf '%s' "$c"
			return 0
		fi
	done
	return 1
}
chrome=$(find_chrome) || { echo "render-cover.sh: Chrome or Chromium not found (set CHROME=)" >&2; exit 1; }

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
escaped_subtitle=$(printf '%s' "$subtitle" | sed -e 's/[&|\\]/\\&/g')
sed -e "s|@@VERSION@@|$version|g" \
	-e "s|@@SUBTITLE@@|$escaped_subtitle|g" \
	-e "s|@@EDITION@@|$edition|g" \
	-e "s|@@EYEBROW@@|$eyebrow|g" \
	-e "s|@@TITLE_SUFFIX@@|$title_suffix|g" \
	-e "s|@@FONT_DIR@@|file://$here/fonts|g" \
	"$here/cover-template.html" >"$work/cover.html"

mkdir -p "$(dirname "$out")"
"$chrome" --headless=new --disable-gpu --no-sandbox --hide-scrollbars \
	--user-data-dir="$work/profile" --allow-file-access-from-files \
	--window-size=794,1123 --force-device-scale-factor=2 \
	--virtual-time-budget=2000 \
	--screenshot="$out" "file://$work/cover.html" >/dev/null 2>&1
[[ -s $out ]] || { echo "render-cover.sh: Chrome wrote no image" >&2; exit 1; }
