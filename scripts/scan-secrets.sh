#!/usr/bin/env bash
# Scan a repository for secrets with gitleaks (MIT): its whole git history, then its current files.
# Downloads the pinned version into .tools/ the first time and checks its sha256.
# usage: scripts/scan-secrets.sh [repository]
set -euo pipefail

version=8.30.0
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tool="$root/.tools/gitleaks-$version"

if [[ ! -x "$tool" ]]; then
	case "$(uname -s)-$(uname -m)" in
	Linux-x86_64) build=linux_x64 sum=79a3ab579b53f71efd634f3aaf7e04a0fa0cf206b7ed434638d1547a2470a66e ;;
	Linux-aarch64) build=linux_arm64 sum=b4cbbb6ddf7d1b2a603088cd03a4e3f7ce48ee7fd449b51f7de6ee2906f5fa2f ;;
	Darwin-arm64) build=darwin_arm64 sum=b251ab2bcd4cd8ba9e56ff37698c033ebf38582b477d21ebd86586d927cf87e7 ;;
	*)
		echo "scan-secrets: no pinned gitleaks for $(uname -s) $(uname -m)" >&2
		exit 2
		;;
	esac
	tmp="$(mktemp -d)"
	trap 'rm -rf "$tmp"' EXIT
	curl -fsSL --retry 3 -o "$tmp/gitleaks.tar.gz" \
		"https://github.com/gitleaks/gitleaks/releases/download/v$version/gitleaks_${version}_$build.tar.gz"
	echo "$sum  $tmp/gitleaks.tar.gz" | shasum -a 256 -c - >/dev/null
	tar -xzf "$tmp/gitleaks.tar.gz" -C "$tmp" gitleaks
	mkdir -p "$root/.tools"
	mv "$tmp/gitleaks" "$tool"
fi


repo="${1:-$root}"
git -C "$repo" rev-parse --verify -q HEAD >/dev/null || {
	echo "scan-secrets: $repo has no git history to scan" >&2
	exit 2
}

# "gitleaks:allow" comments are ignored on purpose: a comment must not be able to switch the scan off.
"$tool" git --no-banner --redact --ignore-gitleaks-allow "$repo"

# Then the files as they are now. This covers work that is not committed yet, and merge commits, which the history scan skips.
files="$(mktemp -d)"
trap 'rm -rf "$files" "${tmp:-$files}"' EXIT
git -C "$repo" ls-files -z --cached --others --exclude-standard | while IFS= read -r -d '' file; do
	if [[ -f "$repo/$file" && ! -L "$repo/$file" ]]; then
		mkdir -p "$files/$(dirname "$file")"
		cp "$repo/$file" "$files/$file"
	fi
done
"$tool" dir --no-banner --redact --ignore-gitleaks-allow "$files"
