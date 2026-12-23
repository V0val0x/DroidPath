#!/bin/sh
# Install the compared tools, pinned, in one throwaway directory outside the repository, and write DIR/run.sh,
# the only way compare.py starts them. macOS only: it uses sandbox-exec.
#
#   sh setup_third_party.sh DIR        (DIR must not exist)
#
# run.sh gives a tool an empty environment, a throwaway HOME, no USB access, no network except localhost, no
# default adb server (port 5037, the one that sees a phone) and an adb that only accepts emulator-5554.
set -eu
[ $# -eq 1 ] || { sed -n '2,10p' "$0"; exit 2; }
[ ! -e "$1" ] || { echo "$1 exists" >&2; exit 2; }
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$1"
DIR=$(cd "$1" && pwd -P)
# Two tools put a unix socket under HOME, and socket paths are limited to 103 characters.
THOME=$(mktemp -d "${TMPDIR:-/tmp}/cmp.XXXX")
NODE_BIN=$(dirname "$(command -v node)")
UV=$(command -v uv)
clean() { env -i PATH="$NODE_BIN:/usr/bin:/bin" HOME="$THOME" LANG=en_US.UTF-8 PBR_VERSION=2.12.0 "$@"; }

for spec in mobile-mcp=@mobilenext/mobile-mcp@1.0.23 agent-device=agent-device@0.22.10; do
  mkdir "$DIR/${spec%%=*}"
  (cd "$DIR/${spec%%=*}" && clean npm init -y >/dev/null &&
    clean npm install --ignore-scripts --no-audit --no-fund "${spec#*=}")
done
for spec in android-mcp==0.3.0 mobilerun==1.0.0 uiautomator2==3.15.2; do
  clean "$UV" venv -q --python 3.13 "$DIR/${spec%%=*}"
  clean "$UV" pip install -q --python "$DIR/${spec%%=*}/bin/python" "$spec"
done
clean "$UV" venv -q --python 3.13 "$DIR/measure"
clean "$UV" pip install -q --python "$DIR/measure/bin/python" tiktoken==0.14.0

# The adb shim of device_guard.py, bound to the private adb server on port 5099.
mkdir -p "$DIR/guard/platform-tools"
python3 - "$HERE/../common" "$DIR/guard/platform-tools/adb" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import device_guard as g
shim = g._SHIM.format(real=g._quote(g.find_adb()), serial=g._quote("emulator-5554"))
shim = shim.replace("REAL=", "export ANDROID_ADB_SERVER_PORT=5099\nREAL=", 1).replace('"5037"', '"5099"')
open(sys.argv[2], "w").write(shim)
PY
chmod 755 "$DIR/guard/platform-tools/adb"

profile() {
  echo '(version 1)(allow default)(deny iokit-open*)'
  [ "$1" = net ] || echo '(deny network-outbound (remote tcp))(allow network-outbound (remote tcp "localhost:*"))
(deny network-outbound (remote udp))'
  echo '(deny network-outbound (remote tcp "localhost:5037"))'
  for path in .ssh .aws .droidpath .android; do echo "(deny file-read* (subpath \"$HOME/$path\"))"; done
  echo '(allow process-exec (with no-sandbox) (literal "/bin/ps"))' # setuid, refused in a sandbox otherwise
}
profile local > "$DIR/tool.sb"
profile net > "$DIR/tool-net.sb"
cat > "$DIR/run.sh" <<RUN
#!/bin/sh
P=$DIR/tool.sb
[ "\$1" = --net ] && { P=$DIR/tool-net.sb; shift; }
exec env -i PATH=$DIR/guard/platform-tools:$NODE_BIN:/usr/bin:/bin HOME=$THOME LANG=en_US.UTF-8 \\
  ANDROID_HOME=$DIR/guard ANDROID_SDK_ROOT=$DIR/guard ANDROID_ADB_SERVER_PORT=5099 ANDROID_SERIAL=emulator-5554 \\
  ANDROID_MCP_DEVICE=emulator-5554 ADBUTILS_ADB_PATH=$DIR/guard/platform-tools/adb MOBILECLI_HOME=$THOME \\
  MOBILEMCP_DISABLE_TELEMETRY=1 DO_NOT_TRACK=1 sandbox-exec -f \$P "\$@"
RUN
chmod 755 "$DIR/run.sh"
echo "installed in $DIR, throwaway HOME $THOME"
