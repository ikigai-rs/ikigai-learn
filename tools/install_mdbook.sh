#!/bin/sh
# Install the pinned mdBook, checked against its digest, for the release builder.
#
#   tools/install_mdbook.sh DIR      # then: MDBOOK=DIR/mdbook
#
# tools/install_lectern.sh runs it for its environment's bin/, where the builder finds it.
#
# A release must rebuild byte for byte at its tag, so the builder runs exactly one mdBook
# (tools/chapter.py's MDBOOK_VERSION) and refuses any other. This fetches mdBook's own
# release archive for x86_64 Linux (the CI runner) and checks it against the SHA-256 the
# mdBook release publishes for that asset before unpacking it. mdBook runs only in the
# builder, never in an endpoint.
set -eu

dir=${1:?usage: tools/install_mdbook.sh DIR}
version=0.5.4
asset="mdbook-v${version}-x86_64-unknown-linux-gnu.tar.gz"
sha256=3f28de05dafca9d0f2eab99c662116b0e37b89b1d96a08f8f430b9eeae958cd7

mkdir -p "$dir"
curl --fail --silent --show-error --location --proto '=https' --tlsv1.2 \
  -o "$dir/$asset" "https://github.com/rust-lang/mdBook/releases/download/v${version}/${asset}"
echo "$sha256  $dir/$asset" | sha256sum --check --quiet
tar -xzf "$dir/$asset" -C "$dir" mdbook
rm "$dir/$asset"
"$dir/mdbook" --version
