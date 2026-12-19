#!/usr/bin/env bash
# Only in a new hosted runner, never on a desktop.
set -euo pipefail
umask 022
[[ $CI == 1 && $RW_DIR == /*/release-window && -z ${DISPLAY:-} && $(id -u) != 0 ]]
root=$PWD
mkdir -m700 "$RW_DIR" "$root/evidence"
cd "$RW_DIR"
export HOME=$PWD/home TMPDIR=$PWD/tmp XDG_RUNTIME_DIR=$PWD/runtime
mkdir -m700 "$HOME" "$TMPDIR" "$XDG_RUNTIME_DIR" kit deps packages
export PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
step=source
trap 'printf "Acceptance stopped at %s (line %s)\n" "$step" "$LINENO" >&2' ERR
(cd "$root"; sha256sum -c ci/app.sha256; python3 -I ci/test_contract.py)
docker version --format '{{.Server.Version}}'
sha=ef14265c0bc314514f5bffd8a0f490b27ece7ab7
fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --retry 1 --max-time 70 -o "$2" "$1"; }
fetch "https://codeload.github.com/SparcleHQ/bolt-apps/tar.gz/$sha" kit.tgz
echo 'aed8534817757dd28d6acc4130074794695084c58a47e26b5d0edb0b97768e51  kit.tgz' | sha256sum -c -
tar -xzf kit.tgz --strip-components=1 -C kit
cp -R "$root/apps/release-window" kit/apps/
(
  cd kit
  node toolkit/bin/bolt-apps.mjs lint apps/release-window --allow-live --json
  node toolkit/bin/bolt-apps.mjs verify apps/release-window
  export GIT_DIR="$root/.git" GIT_INDEX_FILE="$RW_DIR/scan.index" GIT_WORK_TREE="$PWD"
  export GIT_OBJECT_DIRECTORY="$RW_DIR/scan-objects"
  mkdir "$GIT_OBJECT_DIRECTORY"
  git -c core.autocrlf=false add -f --all -- .
  test "$(git ls-files apps/release-window | wc -l)" = 3
  node --test toolkit/test/leak-scan.test.mjs toolkit/test/live-apps.test.mjs \
    toolkit/test/stack-184.test.mjs toolkit/test/row-stack-185.test.mjs toolkit/test/tabs-185.test.mjs
)
step=dependencies
# All additional packages come from signed Ubuntu indexes and are extracted
# in the temporary directory. No elevated command, system install or service.
mkdir -p lists/partial cache/archives/partial
for suite in noble noble-updates noble-security; do
  echo "deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] https://snapshot.ubuntu.com/ubuntu/20261219T000000Z $suite main universe"
done > ubuntu.list
opts=(-o Dir::State::lists="$PWD/lists" -o Dir::Cache="$PWD/cache"
      -o Dir::Etc::sourcelist="$PWD/ubuntu.list" -o Dir::Etc::sourceparts=-
      -o Acquire::Languages=none -o Acquire::Retries=2)
apt-get "${opts[@]}" update -qq --error-on=any
check_index() {
  local files=(lists/*_dists_"$1"_InRelease)
  [[ ${#files[@]} = 1 ]]
  echo "$2  ${files[0]}" | sha256sum -c -
}
check_index noble cdb2f31d809f589719a53c6ad15f255b27569c4059542ada282aaa21b8e164b0
check_index noble-updates d8bcd037b705688931c1fcfccc38f6e2091e061eefa60b434c78f60fb03a067a
check_index noble-security 5bdd6e0042e9cb01b1dc66b0f7cc25eeb3a76d53685412401fbfb4fc855600f7
# WebKit expects its helper processes at fixed absolute paths. Construct
# a temporary read-only image from the extracted files. No host installation.
image=ubuntu@sha256:b70dd3c4c01054b2d52f59986b17a9b070612a0a8eee1bc8a8dde885bd120e18
docker run --rm --network none --read-only --cap-drop ALL --security-opt=no-new-privileges \
  --user 1000:1000 "$image" cat /var/lib/dpkg/status > base.status
opts+=(-o Dir::State::status="$PWD/base.status")
apt-get "${opts[@]}" -s --no-install-recommends install minisign xdotool openbox tesseract-ocr tesseract-ocr-eng \
  ca-certificates fonts-dejavu-core fontconfig xkb-data x11-xkb-utils xauth xvfb dbus-x11 dbus-daemon \
  libgl1-mesa-dri libegl-mesa0 xdg-dbus-proxy libglib2.0-bin glib-networking gsettings-desktop-schemas \
  gnome-keyring libsecret-1-0 libsecret-tools dbus-bin python3 python3-gi gir1.2-gtk-3.0 ffmpeg \
  shared-mime-info adwaita-icon-theme libgdk-pixbuf2.0-bin libgtk-3-bin \
  xdg-utils \
  libayatana-appindicator3-1 libwebkit2gtk-4.1-0 \
  | awk '$1=="Inst"{print $2}' > needed
if [[ -s needed ]]; then
  (cd packages && xargs apt-get "${opts[@]}" -qq download < ../needed)
  for f in packages/*.deb; do dpkg-deb -x "$f" deps; done
fi
step=verify_release
(
export PATH="$PWD/deps/usr/bin:$PATH"
lib="$PWD/deps/usr/lib/x86_64-linux-gnu"
LD_LIBRARY_PATH="$lib" glib-compile-schemas deps/usr/share/glib-2.0/schemas
# Populate only the temporary image data used by the native GTK file chooser.
LD_LIBRARY_PATH="$lib" update-mime-database deps/usr/share/mime
test -s deps/usr/share/mime/mime.cache
if [[ -x deps/usr/bin/gtk-update-icon-cache ]]; then
  LD_LIBRARY_PATH="$lib" gtk-update-icon-cache -f -t deps/usr/share/icons/Adwaita
fi
mkdir -p deps/etc/ssl/certs
cat deps/usr/share/ca-certificates/mozilla/*.crt > deps/etc/ssl/certs/ca-certificates.crt
base=https://github.com/SparcleHQ/sparcle.app/releases/download/v1.0.5
file=Bolt-Enterprise-1.0.5-x86_64-unknown-linux-gnu.AppImage
for f in SHA256SUMS SHA256SUMS.minisig; do fetch "$base/$f" "$f"; done
# Current manifest key from https://sparcle.app/trust/verify-download/
LD_LIBRARY_PATH="$lib" minisign -Vm SHA256SUMS -P 'RWQBt+ogkSEKs9EHr6yPmogrPedM92bneMQlz4SZS2bpSfzhABNpJ7vk'
awk -v f="$file" '$2==f || $2=="*"f {print $1 "  " f}' SHA256SUMS > chosen.sha
[[ $(wc -l < chosen.sha) == 1 ]]
fetch "$base/$file" "$file"
sha256sum -c chosen.sha
echo "e651bd9d70360d01adb5d4b8ad713fa5d003279236f12e82f894297ce7e0c6cf  $file" | sha256sum -c -
# Do not execute the verified file on the host. Only the disposable
# offline extraction container receives it, with no host bind mount.
mkdir extract
cp "$file" extract/Boltex.AppImage
)
test -x deps/usr/lib/x86_64-linux-gnu/webkit2gtk-4.1/WebKitNetworkProcess
# Some Ubuntu archives still have top-level lib/ or bin/ entries.
# Preserve the base image's usr-merge symlinks and overlay only real paths.
for sub in lib lib64 bin sbin; do
  if [[ -d deps/$sub && ! -L deps/$sub ]]; then
    mkdir -p "deps/usr/$sub"
    cp -an "deps/$sub/." "deps/usr/$sub/"
  fi
done
test -x deps/usr/bin/Xvfb
test -x deps/usr/bin/python3 || test -L deps/usr/bin/python3
test -s deps/etc/ssl/certs/ca-certificates.crt
step=build
mkdir build
mv deps build/
cat > extract/Dockerfile <<DOCKER
FROM $image
COPY --chown=1000:1000 --chmod=0555 Boltex.AppImage /input.AppImage
USER 1000
DOCKER
docker build --network=none --tag release-window-extract:local extract
step=extract
docker run --rm --network none --read-only --cap-drop ALL --security-opt=no-new-privileges \
  --user 1000:1000 --pids-limit 128 --tmpfs /stage:rw,nosuid,nodev,noexec,size=2g,mode=1777 \
  release-window-extract:local bash -euc '
    cd /stage
    test "$(id -u)" = 1000
    test ! -w /input.AppImage
    /input.AppImage --appimage-extract > /dev/null
    test -f squashfs-root/AppRun
    tar -C squashfs-root -cf - .
  ' > build/app-root.tar
test -s build/app-root.tar
cp extract/Boltex.AppImage build/
step=build
cp "$root"/ci/{session.sh,folder.py,gui.py,inspect_feed.py,match.py,first_run.py} build/
cp "$root/apps/release-window/utilities/release-window.yaml" build/
cat > build/Dockerfile <<DOCKER
FROM $image
COPY deps/usr/ /usr/
COPY deps/etc/ /etc/
ADD --chown=1000:1000 app-root.tar /opt/boltex/
COPY --chown=1000:1000 --chmod=0555 Boltex.AppImage /test/
COPY *.py session.sh release-window.yaml /test/
USER 1000
DOCKER
docker build --network=none --tag release-window-check:local build
step=integration
chmod 0770 "$root/evidence"
docker run --rm --init --read-only --user "1000:$(id -g)" --cap-drop ALL \
  --security-opt=no-new-privileges --pids-limit 768 --shm-size 384m \
  --tmpfs /tmp:rw,nosuid,nodev,size=1800m --volume "$root/evidence:/evidence:rw" \
  release-window-check:local bash /test/session.sh
test -s "$root/evidence/result.json"
test -s "$root/evidence/interaction.mp4"
