#!/bin/sh
# Install the pinned mdBook, checked against its digest, for the release builder.
#
#   tools/install_mdbook.sh DIR      # then: MDBOOK=DIR/mdbook
#
# tools/install_lectern.sh runs it for its environment's bin/, where the builder finds it,
# unless MDBOOK is already set.
#
# A release must rebuild byte for byte at its tag, so the builder runs exactly one mdBook
# (tools/chapter.py's MDBOOK_VERSION) and refuses any other. This fetches mdBook's own
# release archive for the machine it runs on and checks it against the SHA-256 the mdBook
# release publishes for that asset before unpacking it. Three platforms are pinned: x86_64
# Linux (the CI runner), Apple silicon (where course authors work) and ARM Linux. Any other
# is refused; install mdBook 0.5.4 another way and set MDBOOK to it. mdBook runs only in
# the builder, never in an endpoint.
set -eu

dir=${1:?usage: tools/install_mdbook.sh DIR}
version=0.5.4
os=$(uname -s)
arch=$(uname -m)
# Each digest is the one GitHub lists for the asset in mdBook's v0.5.4 release.
case "$os $arch" in
  "Linux x86_64")
    target=x86_64-unknown-linux-gnu
    sha256=3f28de05dafca9d0f2eab99c662116b0e37b89b1d96a08f8f430b9eeae958cd7 ;;
  "Darwin arm64" | "Darwin aarch64")
    target=aarch64-apple-darwin
    sha256=03e8a6d8b13a2971e0b3280affd03b388373c1485e26f73407c3a76b0b1838df ;;
  "Linux aarch64" | "Linux arm64")
    target=aarch64-unknown-linux-musl
    sha256=753e5c5c363ee8a56972344dcf91466f005a51db84a7aeffe427ae3ef83d6d44 ;;
  *)
    echo "install_mdbook: mdBook ${version} is pinned here for x86_64 Linux, ARM Linux and Apple silicon, not ${os} ${arch}: install mdBook ${version} another way and set MDBOOK to its path." >&2
    exit 2 ;;
esac
asset="mdbook-v${version}-${target}.tar.gz"

# sha256sum is not on every Mac; shasum is.
digest() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | cut -d ' ' -f 1
  else
    shasum -a 256 "$1" | cut -d ' ' -f 1
  fi
}

mkdir -p "$dir"
curl --fail --silent --show-error --location --proto '=https' --tlsv1.2 \
  -o "$dir/$asset" "https://github.com/rust-lang/mdBook/releases/download/v${version}/${asset}"
got=$(digest "$dir/$asset")
if [ "$got" != "$sha256" ]; then
  rm -f "$dir/$asset"
  echo "install_mdbook: ${asset} has SHA-256 ${got}, not the pinned ${sha256}: nothing was installed; download it again, or install mdBook ${version} another way and set MDBOOK to its path." >&2
  exit 1
fi
tar -xzf "$dir/$asset" -C "$dir" mdbook
rm "$dir/$asset"
"$dir/mdbook" --version
