#!/usr/bin/env python3
"""Bridge Raspberry Pi UART NMEA input to allowed browser origins over WS/WSS."""

import argparse
import asyncio
import ssl
import sys

import serial
from websockets.asyncio.server import serve

from gps_trips import TripRecorder

DEFAULT_ORIGINS = (
    "https://jasonchongcnh.github.io",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
)


class LineFramer:
    """Keep UART timeout fragments until newline; drop oversized/corrupt frames."""

    def __init__(self, max_length=4096):
        self.buffer = bytearray()
        self.max_length = max_length
        self.discarding = False

    def feed(self, chunk):
        lines = []
        for value in chunk:
            if value == 10:
                if not self.discarding:
                    try:
                        line = self.buffer.decode("ascii").strip()
                    except UnicodeDecodeError:
                        line = ""
                    if line.startswith(("$", "!")):
                        lines.append(line)
                self.buffer.clear()
                self.discarding = False
            elif not self.discarding:
                self.buffer.append(value)
                if len(self.buffer) > self.max_length:
                    self.buffer.clear()
                    self.discarding = True
        return lines


def mqtt_lines(payload):
    """Return NMEA-looking lines from an MQTT payload; drop binary or oversized data."""
    try:
        text = payload.decode("ascii")
    except (AttributeError, UnicodeDecodeError):
        return []
    lines = []
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith(("$", "!")) and len(line) <= 4096:
            lines.append(line)
    return lines


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", default="/dev/serial0")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--host", default="127.0.0.1", help="Bind address; default is loopback only")
    parser.add_argument("--ws-port", type=int, default=8765)
    parser.add_argument("--allow-origin", action="append", default=[], help="Additional exact browser origin; repeat as needed")
    parser.add_argument("--certfile", help="TLS certificate chain for direct WSS")
    parser.add_argument("--keyfile", help="TLS private key for direct WSS")
    parser.add_argument("--mqtt-broker", help="MQTT broker hostname (enables MQTT NMEA forwarding; disabled by default)")
    parser.add_argument("--mqtt-port", type=int, default=1883, help="MQTT broker port")
    parser.add_argument("--mqtt-topic", default="holo-map/nmea", help="MQTT topic to subscribe for NMEA sentences")
    parser.add_argument("--mqtt-user", help="MQTT username")
    parser.add_argument("--mqtt-password", help="MQTT password")
    parser.add_argument("--trip-dir", help="Enable onboard recording to this directory")
    args = parser.parse_args()
    if bool(args.certfile) != bool(args.keyfile):
        parser.error("--certfile and --keyfile must be provided together")
    if not 1 <= args.ws_port <= 65535 or args.baud <= 0:
        parser.error("Use a valid port (1..65535) and positive baud rate")
    if not 1 <= args.mqtt_port <= 65535:
        parser.error("Use a valid MQTT port (1..65535)")
    return args


async def main():
    args = parse_args()
    recorder = TripRecorder(args.trip_dir) if args.trip_dir else None
    tls = None
    if args.certfile:
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        tls.load_cert_chain(args.certfile, args.keyfile)
    try:
        uart = serial.Serial(args.device, args.baud, timeout=0.25)
    except serial.SerialException as exc:
        print(f"Cannot open {args.device}: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    clients = set()

    async def websocket_handler(websocket):
        if len(clients) >= 8:
            await websocket.close(code=1013, reason="Too many clients")
            return
        clients.add(websocket)
        try:
            await websocket.wait_closed()
        finally:
            clients.discard(websocket)

    async def send_line(client, line):
        try:
            await asyncio.wait_for(client.send(line + "\n"), timeout=1)
        except Exception:
            clients.discard(client)
            await client.close()

    async def handle_line(line):
        # One pipeline for UART and MQTT input: record (if enabled), then fan out.
        if recorder:
            await asyncio.to_thread(recorder.record, line)
        await asyncio.gather(*(send_line(client, line) for client in tuple(clients)))

    scheme = "wss" if tls else "ws"
    origins = list(dict.fromkeys([*DEFAULT_ORIGINS, *args.allow_origin]))
    print(f"Reading NMEA from {args.device} at {args.baud} baud")
    print(f"WebSocket listening on {scheme}://{args.host}:{args.ws_port}")
    print(f"Allowed browser origins: {', '.join(origins)}")
    framer = LineFramer()
    loop = asyncio.get_running_loop()

    def schedule(line):
        """Queue a line from a non-asyncio thread (the MQTT callback)."""
        future = asyncio.run_coroutine_threadsafe(handle_line(line), loop)
        future.add_done_callback(lambda done: None if done.cancelled() else done.exception())

    # Optional MQTT forwarding: subscribes to an MQTT topic and republishes
    # received NMEA sentences to connected WebSocket browsers.
    # Default: disabled. Enable with --mqtt-broker.
    # NOTE: Mosquitto is used for local testing; for production/cloud
    # deployment, update the broker address and enable TLS/auth as needed.
    mqtt_client = None
    if args.mqtt_broker:
        try:
            import paho.mqtt.client as mqtt
        except ImportError:
            print("paho-mqtt is required for MQTT support. Install with: pip install paho-mqtt",
                  file=sys.stderr)
            raise SystemExit(1)

        mqtt_client = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2)
        if args.mqtt_user:
            mqtt_client.username_pw_set(args.mqtt_user, args.mqtt_password)

        def on_connect(client, userdata, flags, rc, properties=None):
            if rc == 0:
                print(f"Connected to MQTT broker {args.mqtt_broker}:{args.mqtt_port}")
                client.subscribe(args.mqtt_topic)
                print(f"Subscribed to MQTT topic: {args.mqtt_topic}")
            else:
                print(f"Failed to connect to MQTT broker, return code: {rc}")

        def on_message(client, userdata, msg):
            for line in mqtt_lines(msg.payload):
                schedule(line)

        mqtt_client.on_connect = on_connect
        mqtt_client.on_message = on_message

        try:
            mqtt_client.connect(args.mqtt_broker, args.mqtt_port, keepalive=60)
            mqtt_client.loop_start()
            print(f"MQTT forwarding enabled: broker={args.mqtt_broker}:{args.mqtt_port}, "
                  f"topic={args.mqtt_topic}")
        except Exception as exc:
            print(f"Cannot connect to MQTT broker {args.mqtt_broker}:{exc}", file=sys.stderr)
            raise SystemExit(1)

    try:
        async with serve(websocket_handler, args.host, args.ws_port,
                         process_request=recorder.response if recorder else None,
                         origins=origins, ssl=tls, max_size=4096,
                         max_queue=8, close_timeout=2):
            while True:
                chunk = await asyncio.to_thread(uart.read, max(1, min(uart.in_waiting, 4096)))
                for line in framer.feed(chunk):
                    await handle_line(line)
    finally:
        if mqtt_client:
            mqtt_client.loop_stop()
            mqtt_client.disconnect()
        uart.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nUART bridge stopped")
