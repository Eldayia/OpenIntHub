#!/bin/sh
# Builds the OpenINT Hub extension into dist/firefox (manifest v2, Gecko) and
# dist/chromium (manifest v3). POSIX sh: only cp, mkdir, rm, grep and sort are
# needed.
#
#   ./build.sh          rebuild dist/ from scratch
#
# dist/<target>/manifest.json is copied from manifests/; every other file comes
# from src/. The build stops at the first missing file, before touching the
# previous dist/, and checks that the built manifests only reference files
# that were copied.

set -eu

root=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
src=$root/src
dist=$root/dist

# Everything the extension ships, relative to src/ (keep in sync with the
# manifests: both reference background.js and the icons).
files='
background.js
common.js
common.css
icons/icon.svg
icons/icon-16.png
icons/icon-32.png
icons/icon-48.png
icons/icon-96.png
icons/icon-128.png
options/options.css
options/options.html
options/options.js
popup/popup.css
popup/popup.html
popup/popup.js
'

die() {
	printf 'build.sh: %s\n' "$*" >&2
	exit 1
}

# Fail before anything is removed: a broken tree must not replace a good build.
for file in $files; do
	[ -f "$src/$file" ] || die "missing src/$file"
done
for manifest in manifests/manifest.v2.json manifests/manifest.v3.json; do
	[ -f "$root/$manifest" ] || die "missing $manifest"
done

# build_target <name> <manifest>: dist/<name> gets src/ plus that manifest.
build_target() {
	name=$1
	out=$dist/$name
	rm -rf "$out"
	mkdir -p "$out"
	cp -R "$src/." "$out/"
	cp "$root/manifests/$2" "$out/manifest.json"

	# Every file path the manifest references must be in the package.
	for path in $(grep -oE '"[^"]+\.(js|html|css|png|svg)"' "$out/manifest.json" | tr -d '"' | sort -u); do
		[ -f "$out/$path" ] || die "$name: manifest references missing $path"
	done
	printf 'built %s\n' "$out"
}

rm -rf "$dist"
build_target firefox manifest.v2.json
build_target chromium manifest.v3.json
