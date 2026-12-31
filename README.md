# Holo-Map

Traditional Chinese live NMEA trip map, GPX export, and browser-local trip history.

- [Homepage](https://jasonchongcnh.github.io/Holo-Map/) introduces the two tools.
- [Trip dashboard](https://jasonchongcnh.github.io/Holo-Map/bds_map.html) uses a Raspberry Pi UART WebSocket bridge.
- [USB GPS / device location](https://jasonchongcnh.github.io/Holo-Map/raspberry_pi.html) connects directly to a USB GPS/ESP32 in desktop Chrome or Edge, or uses browser geolocation. It also imports GPX, GeoJSON, and KML, including waypoints.

## GitHub Pages

In repository **Settings > Pages**, select **GitHub Actions** as the source. The included workflow checks JavaScript and Python before deploying pushes to `main`; pull requests run checks only. `index.html` is the landing page with links to both tools; it does not redirect automatically. Only the two pages, homepage, shared NMEA parser, and `.nojekyll` are published. Firmware, Python, tests, credentials, and editor settings are excluded from the website artifact.

## Connect the trip dashboard to a Raspberry Pi

GitHub Pages serves the website. The UART bridge runs on your Pi, at an address reachable from the browser. The dashboard's **UART bridge address** field accepts a full WebSocket URL; it remembers that address in this browser. It never connects to a GitHub server for GPS data.

On Raspberry Pi OS, enable the appropriate UART and disable its serial console. Confirm your board's pins, use the receiver's specified power/logic levels, cross TX to RX, and share GND. Check `/dev/serial0` and serial permissions (usually membership in `dialout`). Then:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python uart_nmea_bridge.py --device /dev/serial0 --baud 115200
```

The bridge defaults to `127.0.0.1:8765`, allows the deployed GitHub origin and localhost port 8000, and rejects other/missing browser origins. `--allow-origin` adds an exact origin without a trailing slash; repeat for additional origins. Origin checks protect browser access; they are not authentication for arbitrary non-browser clients. Keep the service on a trusted network or behind an authenticated proxy.

### GitHub Pages HTTPS + secure bridge

An HTTPS page needs a **wss://** bridge with a certificate trusted by the browser. Configure a TLS reverse proxy on the Pi (or another reachable host) to proxy to `127.0.0.1:8765`. Example Caddy configuration, after arranging a real hostname/DNS and a trusted certificate:

```caddyfile
pi.example.com {
    reverse_proxy 127.0.0.1:8765
}
```

Enter `wss://pi.example.com` in the dashboard. `pi.example.com` is an example, not a configured service. The Pi's private address or a `.local` name alone does not provide trusted HTTPS. Do not expose an unauthenticated GPS feed publicly; a private reachable TLS endpoint is preferable.

Alternatively, use an existing trusted certificate directly:

```sh
python uart_nmea_bridge.py --host 0.0.0.0 --certfile /path/fullchain.pem --keyfile /path/privkey.pem
```

Enter `wss://YOUR-CERTIFICATE-HOSTNAME:8765`. Private keys stay on the Pi; `.gitignore` excludes common key files. No key or certificate is bundled.

### MQTT forwarding (testing with Mosquitto)

The UART bridge can also subscribe to an MQTT broker and republish received NMEA sentences to connected WebSocket browsers. This lets an ESP32 or another device publish NMEA to MQTT instead of connecting directly to the bridge.

Enable it with `--mqtt-broker`:

```sh
python uart_nmea_bridge.py --device /dev/serial0 --baud 115200 \
  --mqtt-broker test.mosquitto.org --mqtt-topic holo-map/nmea
```

Optional flags: `--mqtt-port` (default `1883`), `--mqtt-user`, `--mqtt-password`.

**NOTE:** Mosquitto is used for local testing only; it is known to be unstable. For production or cloud deployment, replace the broker address with your own MQTT server and configure TLS/authentication as needed.

When `--trip-dir` is also set, NMEA received through MQTT goes through the same pipeline as UART input: it is recorded to the current trip and broadcast to connected WebSocket browsers.

The browser-facing WebSocket interface is unchanged—open `bds_map.html` and enter the bridge's WebSocket address as usual.

#### MQTT mode in the browser

The dashboard's **連線方式** selector also offers **MQTT（透過代理）**, which subscribes to the broker directly from the browser without the Pi bridge. Enter the broker hostname (no `ws://` or path), a port from 1 to 65535, and the topic. On the HTTPS GitHub Pages site the page requires TLS: tick **使用 TLS 加密連線（wss）** and use the broker's secure WebSocket port (for example 8884 on Mosquitto/HiveMQ or 8084 on EMQX; plain `ws` is usually 9001). Optional username and password fields are sent in the MQTT CONNECT packet; the password is kept only in the page and never written to browser storage. Host, port, topic, TLS and username are remembered in this browser.

### Local HTTP on the Pi

For a trusted local network without TLS, serve this folder on the Pi:

```sh
python3 -m http.server 8000 --bind 0.0.0.0
python uart_nmea_bridge.py --host 0.0.0.0 --allow-origin http://PI-LAN-IP:8000
```

Open `http://PI-LAN-IP:8000/bds_map.html` and enter `ws://PI-LAN-IP:8765`. Replace `PI-LAN-IP` in both places with the actual address. HTTP LAN hosting supports this WebSocket dashboard; Web Serial and browser geolocation need HTTPS or localhost. For USB use, open the GitHub Pages USB page in a supported browser on the computer attached to the USB device.

## Recording and recovery

Start a trip to connect and record; stop to disconnect and save. Completed and imported history entries have GPX export. Trips remain exportable when browser storage is unavailable/full, with an explicit unsaved indication and a page-leave warning until backed up. History lives in this browser profile on this origin, not in GitHub or on the Pi; export backups before clearing browser data or switching origins. Camera and PLY integration are not implemented.

## ESP32 USB firmware

Upload `bds_ant_read.ino` using Arduino IDE with the correct ESP32 board selected. UART1 and USB output use **115200 baud, 8N1**. The sketch retains the original **D4 RX / D3 TX** board aliases, now named `BDS_RX_PIN` and `BDS_TX_PIN`; verify them and replace with your board's actual GPIO numbers if needed. Receiver TX goes to ESP32 RX. Close Arduino Serial Monitor before connecting the browser. The sketch forwards bytes without blocking on newline.

## Checks and local preview

Requires Node.js 24 for tests and Python 3.10+ for the bridge.

```sh
node _sky_test.js
python -m pip install -r requirements.txt
python -m unittest discover -s tests -p 'test_*.py'
python -m http.server 8000
```

Open `http://localhost:8000/`. MapLibre and OpenFreeMap assets require internet access. Coordinates stay in your browser/bridge, but external map requests reveal the viewed map area. No offline map support is implemented. There is no project license yet.

API references: [GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/creating-a-github-pages-site), [WebSocket server TLS/origins](https://websockets.readthedocs.io/en/stable/reference/asyncio/server.html), [Web Serial](https://developer.chrome.com/docs/capabilities/serial).

## Archived prototype

The earlier USB/skyplot files are preserved in [archive/usb-reader](archive/usb-reader/). See [archive notes](archive/README.md) for the folder layout.

## Automatic recording on Raspberry Pi

With Holo-Map checked out at `~/Holo-Map`, connect the GPS to the Pi and stop any
manually running UART bridge before enabling this service. Use the Pi account
that has access to the serial device. The service uses the default UART
`/dev/serial0` at 115200 baud.

```sh
cd ~/Holo-Map
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
mkdir -p ~/.config/systemd/user
cp deploy/holo-map.service ~/.config/systemd/user/
sudo loginctl enable-linger "$(id -un)"
systemctl --user daemon-reload
systemctl --user enable --now holo-map.service
journalctl --user -u holo-map.service -n 30
```

The Pi writes one trip per boot to `~/.local/share/holo-map/trips/`. It saves
valid checksummed GGA or RMC fixes at most once per second, using the Pi's UTC
clock. Recording continues without a browser or network connection. Restarting
the service during the same boot resumes the same trip. Wait for GPS lock
before driving and keep the Pi clock set for accurate GPX timestamps.

### Connect from your phone with Tailscale

Install Tailscale on the Pi and phone and sign both into the same tailnet.
The boot service listens on loopback. On the Pi run:

```sh
sudo tailscale serve --bg http://127.0.0.1:8765
tailscale serve status
```

Follow the prompt to enable HTTPS if needed. Use the full HTTPS hostname
printed by Serve. On your phone, open that URL with `/trips` appended to
download a GPX. For live GPS, open the GitHub Pages trip dashboard and enter
the same hostname with `wss://` in the bridge field. Serve forwards both
requests to the same bridge. Access is controlled by your tailnet policy.

If you installed an earlier service that binds to all interfaces, copy the
updated service file again and run `systemctl --user daemon-reload` and
`systemctl --user restart holo-map.service` before using Serve.

After pulling future updates, run `systemctl --user restart holo-map.service`.
If the checkout is elsewhere, adjust both paths in the installed service file.

## Trip recording with gps_trips.py

`gps_trips.py` is the Python module behind onboard trip recording. It provides:

- `parse_fix(line)` — validates a NMEA GGA/RMC sentence (checksum, coordinate ranges) and returns `(latitude, longitude)` in decimal degrees, or `None` if invalid.
- `TripRecorder(directory)` — appends valid fixes to a per-boot CSV file (`<boot-id>.csv`) in the given directory, at most once per second. It also repairs truncated trailing lines after an interrupted write.
- `TripRecorder.response(connection, request)` — HTTP handler that lists all recorded trips (`GET /trips`) and exports a selected trip as GPX (`GET /trips/<id>.gpx`).

When you run `uart_nmea_bridge.py` with `--trip-dir`, every valid NMEA fix is recorded to CSV **and** broadcast to connected WebSocket browsers at the same time; this also applies to NMEA received through `--mqtt-broker` when both options are enabled. The bridge also serves the trip HTTP endpoints on the same port, so your phone or laptop can download GPX files from `http://<pi-address>:8765/trips` without opening a browser on the Pi itself.

Example usage together:

```sh
python uart_nmea_bridge.py --device /dev/serial0 --baud 115200 \
  --host 0.0.0.0 --ws-port 8765 \
  --trip-dir ~/.local/share/holo-map/trips
```

The systemd service in `deploy/holo-map.service` uses exactly this configuration. Trips are written to `~/.local/share/holo-map/trips/`, one CSV per boot, named by the Pi's boot ID. Recording continues without a browser or network connection; wait for GPS lock before driving and keep the Pi clock set for accurate GPX timestamps.

