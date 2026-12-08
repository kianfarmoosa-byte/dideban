#!/usr/bin/env bash
# Start Dideban plus a preview relay in one step.
#
#   ./preview.sh            # demo database (sample data, safe to explore)
#   ./preview.sh --live     # real database in ~/.dideban-logistics/live.sqlite
#
# The app itself only listens on 127.0.0.1 and rejects any other Host header.
# The relay listens on 0.0.0.0:$RELAY_PORT and forwards to the app with the
# Host header rewritten, so the cloud preview panel can reach it.
#
# Overrides: APP_PORT=8765 RELAY_PORT=3000 RUNDIR=/tmp/dideban-preview
# Stop with: kill "$(cat "$RUNDIR/app.pid")" "$(cat "$RUNDIR/relay.pid")"
set -euo pipefail
cd "$(dirname "$0")"

APP_PORT="${APP_PORT:-8765}"
RELAY_PORT="${RELAY_PORT:-3000}"
RUNDIR="${RUNDIR:-${TMPDIR:-/tmp}/dideban-preview}"
MODE_ARGS=(--demo)

for arg in "$@"; do
  case "$arg" in
    --demo) MODE_ARGS=(--demo) ;;
    --live) MODE_ARGS=() ;;
    -h|--help)
      cat <<'USAGE'
Start Dideban plus a preview relay in one step.

  ./preview.sh            # demo database (sample data, safe to explore)
  ./preview.sh --live     # real database in ~/.dideban-logistics/live.sqlite

The app only listens on 127.0.0.1 and rejects any other Host header. The relay
listens on 0.0.0.0:$RELAY_PORT and forwards to the app with the Host header
rewritten, so the cloud preview panel can reach it.

Overrides: APP_PORT=8765 RELAY_PORT=3000 RUNDIR=/tmp/dideban-preview
Stop with: kill "$(cat "$RUNDIR/app.pid")" "$(cat "$RUNDIR/relay.pid")"
USAGE
      exit 0 ;;
    *) echo "unknown option: $arg (use --demo or --live)" >&2; exit 2 ;;
  esac
done

mkdir -p "$RUNDIR"

stop_pid_file() {
  local file="$1" pid
  [ -f "$file" ] || return 0
  pid="$(cat "$file" 2>/dev/null || true)"
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || true
    for _ in $(seq 1 50); do
      kill -0 "$pid" 2>/dev/null || break
      sleep 0.1
    done
  fi
  rm -f "$file"
}

port_open() {
  (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null || return 1
  exec 3>&- 2>/dev/null || true
  return 0
}

wait_port() {
  for _ in $(seq 1 150); do
    port_open "$1" && return 0
    sleep 0.2
  done
  return 1
}

http_ok() {
  python3 - "$1" <<'PY'
import sys, urllib.request
port = sys.argv[1]
try:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=10) as r:
        print("GET / ->", r.status)
        sys.exit(0 if r.status == 200 else 1)
except Exception as e:
    print("GET / failed:", e)
    sys.exit(1)
PY
}

stop_pid_file "$RUNDIR/app.pid"
stop_pid_file "$RUNDIR/relay.pid"

nohup python3 app.py ${MODE_ARGS[@]+"${MODE_ARGS[@]}"} --no-browser --port "$APP_PORT" \
  > "$RUNDIR/app.log" 2>&1 &
echo $! > "$RUNDIR/app.pid"

if ! wait_port "$APP_PORT"; then
  echo "app did not start; see $RUNDIR/app.log:" >&2
  tail -n 20 "$RUNDIR/app.log" >&2 || true
  exit 1
fi

cat > "$RUNDIR/relay.py" <<'PY'
# Preview relay: forwards to the loopback-only app with the Host header fixed,
# and relaxes the app's CSP so the page may be shown inside the preview iframe.
import http.client, os, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UP_HOST = '127.0.0.1'
UP_PORT = int(os.environ.get('APP_PORT', '8765'))
LISTEN_PORT = int(os.environ.get('RELAY_PORT', '3000'))

HOP_BY_HOP = {
    'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization',
    'te', 'trailers', 'transfer-encoding', 'upgrade', 'host', 'content-length',
}


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    server_version = 'DidebanPreviewRelay'

    def _relay(self):
        length = int(self.headers.get('Content-Length') or 0)
        body = self.rfile.read(length) if length else None
        headers = {k: v for k, v in self.headers.items()
                   if k.lower() not in HOP_BY_HOP}
        headers['Host'] = '%s:%d' % (UP_HOST, UP_PORT)
        headers['Connection'] = 'close'

        conn = http.client.HTTPConnection(UP_HOST, UP_PORT, timeout=30)
        try:
            conn.request(self.command, self.path, body=body, headers=headers)
            resp = conn.getresponse()
            data = resp.read()
            self.send_response(resp.status)
            for key, value in resp.getheaders():
                low = key.lower()
                if low in ('connection', 'keep-alive', 'transfer-encoding',
                           'content-length', 'x-frame-options'):
                    continue
                if low == 'content-security-policy':
                    value = (value
                             .replace("frame-ancestors 'none'", 'frame-ancestors *')
                             .replace("frame-ancestors 'self'", 'frame-ancestors *'))
                self.send_header(key, value)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Connection', 'close')
            self.end_headers()
            if self.command != 'HEAD':
                self.wfile.write(data)
        except Exception as exc:  # upstream down or broken pipe
            try:
                self.send_error(502, 'relay error: %s' % exc)
            except Exception:
                pass
        finally:
            conn.close()

    do_GET = do_POST = do_HEAD = do_PUT = do_DELETE = do_OPTIONS = _relay

    def log_message(self, fmt, *args):
        sys.stderr.write('%s - %s\n' % (self.address_string(), fmt % args))


srv = ThreadingHTTPServer(('0.0.0.0', LISTEN_PORT), Handler)
srv.daemon_threads = True
print('relay listening on 0.0.0.0:%d -> %s:%d' % (LISTEN_PORT, UP_HOST, UP_PORT),
      flush=True)
srv.serve_forever()
PY

APP_PORT="$APP_PORT" RELAY_PORT="$RELAY_PORT" nohup python3 "$RUNDIR/relay.py" \
  > "$RUNDIR/relay.log" 2>&1 &
echo $! > "$RUNDIR/relay.pid"

if ! wait_port "$RELAY_PORT"; then
  echo "relay did not start; see $RUNDIR/relay.log:" >&2
  tail -n 20 "$RUNDIR/relay.log" >&2 || true
  exit 1
fi

echo "--- app.log ---"
cat "$RUNDIR/app.log"
echo "--- check ---"
if ! http_ok "$RELAY_PORT"; then
  echo "relay is listening but the app did not answer through it." >&2
  exit 1
fi

echo "app:   http://127.0.0.1:$APP_PORT/"
echo "relay: http://0.0.0.0:$RELAY_PORT/ (show this port in the Browser panel)"
echo "logs:  $RUNDIR/app.log $RUNDIR/relay.log"
echo "stop:  kill \"\$(cat $RUNDIR/app.pid)\" \"\$(cat $RUNDIR/relay.pid)\""
