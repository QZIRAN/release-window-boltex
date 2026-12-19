#!/usr/bin/env bash
set -euo pipefail
[[ $(id -u) = 1000 && -e /.dockerenv && ! -e /var/run/docker.sock && -z ${DISPLAY:-} ]]
grep -Eq '^CapEff:[[:space:]]+0+$' /proc/self/status
grep -Eq '^NoNewPrivs:[[:space:]]+1$' /proc/self/status
umask 077
export LANG=C.UTF-8 CI=1 NO_AT_BRIDGE=1
mkdir -m700 /tmp/window
cd /tmp/window
export HOME=$PWD/home TMPDIR=$PWD/tmp XDG_RUNTIME_DIR=$PWD/runtime
mkdir -m700 "$HOME" "$TMPDIR" "$XDG_RUNTIME_DIR"
export XDG_CONFIG_HOME=$HOME/.config XDG_CACHE_HOME=$HOME/.cache XDG_DATA_HOME=$HOME/.local/share XDG_STATE_HOME=$HOME/.local/state
mkdir -p "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" "$XDG_DATA_HOME/applications" "$XDG_STATE_HOME"
# A local directory handler receives the Open folder target. No URI interception.
cat > "$XDG_DATA_HOME/applications/window-directory.desktop" <<'ENTRY'
[Desktop Entry]
Type=Application
Name=Test directory receiver
Exec=/usr/bin/python3 -I /test/folder.py %f
MimeType=inode/directory;
Terminal=false
NoDisplay=true
ENTRY
printf '[Default Applications]\ninode/directory=window-directory.desktop;\n' > "$XDG_CONFIG_HOME/mimeapps.list"
gio mime inode/directory | grep -q window-directory.desktop
export XDG_CURRENT_DESKTOP=GNOME
test -w /evidence
# Extracted packages do not run the update-alternatives scripts.
# Use the reference BLAS and LAPACK libraries from the signed archives.
libs=/usr/lib/x86_64-linux-gnu
test -r "$libs/blas/libblas.so.3"
test -r "$libs/lapack/liblapack.so.3"
export LD_LIBRARY_PATH="$libs/blas:$libs/lapack"
ffmpeg -version > /dev/null
ffprobe -version > /dev/null
loader="$libs/gdk-pixbuf-2.0/gdk-pixbuf-query-loaders"
if test -x "$loader"; then
  "$loader" > "$TMPDIR/loaders.cache"
  export GDK_PIXBUF_MODULE_FILE="$TMPDIR/loaders.cache"
fi
python3 -I -c "from gi.repository import Gio; assert Gio.content_type_guess(\"a.png\", None)[0] == \"image/png\""
test -x /usr/lib/x86_64-linux-gnu/webkit2gtk-4.1/WebKitNetworkProcess
python3 -I -c "import ssl; assert ssl.create_default_context().get_ca_certs()"
export GDK_BACKEND=x11 LIBGL_ALWAYS_SOFTWARE=1 OMP_THREAD_LIMIT=1
export WEBKIT_DISABLE_DMABUF_RENDERER=1 WEBKIT_DISABLE_COMPOSITING_MODE=1
# The settings panel takes the entire display. External decorations
# would place the last part of the application outside X11 bounds.
cat > wm.xml <<XML
<openbox_config xmlns="http://openbox.org/3.4/rc">
  <keyboard/>
  <theme><keepBorder>no</keepBorder></theme>
  <applications>
<application class="*"><decor>no</decor></application>
  </applications>
</openbox_config>
XML
timeout 180s xvfb-run -a -s "-screen 0 1440x960x24 -nolisten tcp" \
  dbus-run-session -- /usr/bin/python3 -B -u /test/gui.py
