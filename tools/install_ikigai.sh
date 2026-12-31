#!/bin/sh
# Install the pinned ikigai, checked against its digest, for the release builder's replay of
# runnable code blocks (tools/runnable.py, ledger #4461).
#
#   tools/install_ikigai.sh DIR      # then: IKIGAI=DIR/ikigai
#
# tools/install_lectern.sh runs it for its environment's bin/, where the builder finds it,
# unless IKIGAI is already set.
#
# A course's runnable code is checked against exactly one ikigai (tools/runnable.py's
# IKIGAI_VERSION), and the builder refuses any other. This fetches the archive of ikigai-cli's
# release ikigai-cli-v0.8.2 for the machine it runs on and checks it against the SHA-256
# written here, the one the release publishes beside that asset, before unpacking it. The
# release has three platforms: x86_64 Linux (the CI runner), Apple silicon (where course
# authors work) and ARM Linux. Any other is refused; build ikigai-cli 0.8.2 another way and set
# IKIGAI to it. ikigai runs only in the builder, never in an endpoint.
set -eu

dir=${1:?usage: tools/install_ikigai.sh DIR}
version=0.8.2
os=$(uname -s)
arch=$(uname -m)
# Each digest is the one in the asset's .sha256 file in ikigai-cli's ikigai-cli-v0.8.2 release.
case "$os $arch" in
  "Linux x86_64")
    target=x86_64-unknown-linux-gnu
    sha256=b7a55cef88187e0fc124e0c8cea392aee7dbf8fbe91f39c46e1fb9c0dfedd1e0 ;;
  "Darwin arm64" | "Darwin aarch64")
    target=aarch64-apple-darwin
    sha256=c6c0d94adc0767d6c1b2fa69f2f5ccd486b1bedd31baf9da1ab49a70e1a8383c ;;
  "Linux aarch64" | "Linux arm64")
    target=aarch64-unknown-linux-gnu
    sha256=82c1de13eff40b30a26b3debc201b85086691ec8594fc31d627f6e910eef4155 ;;
  *)
    echo "install_ikigai: ikigai ${version} is pinned here for x86_64 Linux, ARM Linux and Apple silicon, not ${os} ${arch}: build ikigai-cli ${version} another way (cargo install ikigai-cli --version ${version} --locked) and set IKIGAI to its path." >&2
    exit 2 ;;
esac
asset="ikigai-ikigai-cli-v${version}-${target}.tar.gz"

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
  -o "$dir/$asset" "https://github.com/ikigai-rs/ikigai-cli/releases/download/ikigai-cli-v${version}/${asset}"
got=$(digest "$dir/$asset")
if [ "$got" != "$sha256" ]; then
  rm -f "$dir/$asset"
  echo "install_ikigai: ${asset} has SHA-256 ${got}, not the pinned ${sha256}: nothing was installed; download it again, or build ikigai-cli ${version} another way and set IKIGAI to its path." >&2
  exit 1
fi
tar -xzf "$dir/$asset" -C "$dir" ikigai
rm "$dir/$asset"
"$dir/ikigai" --version
