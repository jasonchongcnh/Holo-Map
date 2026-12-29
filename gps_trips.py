"""Persist one GPS trip per Linux boot and serve GPX snapshots."""

import csv
from datetime import datetime, timezone
from html import escape
from http import HTTPStatus
import os
from pathlib import Path
import re
from xml.etree import ElementTree


def parse_fix(line):
    match = re.fullmatch(r'\$([A-Z]{2}(GGA|RMC),[^*\r\n]*)\*([0-9A-Fa-f]{2})', line)
    if not match:
        return None
    body, kind, checksum = match.groups()
    actual = 0
    for char in body:
        actual ^= ord(char)
    if actual != int(checksum, 16):
        return None

    fields = body.split(',')
    if kind == 'GGA':
        if len(fields) < 7 or fields[6] not in tuple('12345678'):
            return None
        position = fields[2:6]
    else:
        if len(fields) < 7 or fields[2] != 'A':
            return None
        position = fields[3:7]

    coordinates = []
    for value, direction, width, hemispheres, limit in (
        (*position[:2], 4, ('N', 'S'), 90),
        (*position[2:], 5, ('E', 'W'), 180),
    ):
        if direction not in hemispheres or not re.fullmatch(rf'\d{{{width}}}(?:\.\d+)?', value):
            return None
        degrees = int(value[:width - 2])
        minutes = float(value[width - 2:])
        if minutes >= 60 or degrees > limit or (degrees == limit and minutes):
            return None
        coordinate = degrees + minutes / 60
        coordinates.append(-coordinate if direction == hemispheres[1] else coordinate)
    return coordinates


class TripRecorder:
    def __init__(self, directory, boot_id=None):
        self.directory = Path(directory)
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if boot_id is None:
            boot_id = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        self.path = self.directory / f'{boot_id}.csv'
        self.last_time = None

    def record(self, line):
        fix = parse_fix(line)
        if fix is None:
            return
        now = datetime.now(timezone.utc).replace(microsecond=0)
        if now == self.last_time:
            return
        with self.path.open('a+b') as journal:
            # Drop an incomplete final line after an interrupted write.
            end = journal.tell()
            if end:
                journal.seek(max(0, end - 256))
                tail_start = journal.tell()
                tail = journal.read()
                journal.truncate(tail_start + tail.rfind(b'\n') + 1)
            lat, lon = fix
            journal.write(f'{now.isoformat()},{lat:.8f},{lon:.8f}\n'.encode('ascii'))
            journal.flush()
            os.fsync(journal.fileno())
        self.last_time = now

    def response(self, connection, request):
        if request.path == '/trips' or request.path == '/trips/':
            files = sorted(self.directory.glob('*.csv'), key=lambda path: path.stat().st_mtime, reverse=True)
            links = []
            for path in files:
                if not re.fullmatch(r'[0-9a-f-]{36}', path.stem):
                    continue
                with path.open(encoding='ascii', errors='replace') as journal:
                    started = journal.readline().split(',')[0]
                current = '（本次開機）' if path == self.path else ''
                links.append(f'<li><a href="/trips/{path.stem}.gpx">下載 GPX {escape(started)} {current}</a></li>')
            listing = f'<ul>{"".join(links)}</ul>' if links else '<p>等待有效 GPS 定位。</p>'
            body = ('<!doctype html><html lang="zh-Hant"><meta charset="utf-8">'
                    '<meta name="viewport" content="width=device-width,initial-scale=1">'
                    '<title>Holo-Map 車載行程</title><h1>Holo-Map 車載行程</h1>' + listing)
            response = connection.respond(HTTPStatus.OK, body)
            response.headers['Content-Type'] = 'text/html; charset=utf-8'
        elif request.path.startswith('/trips/'):
            match = re.fullmatch(r'/trips/([0-9a-f-]{36})\.gpx', request.path)
            path = self.directory / f'{match[1]}.csv' if match else None
            if path is None or not path.is_file():
                return connection.respond(HTTPStatus.NOT_FOUND, 'Trip not found\n')
            root = ElementTree.Element('gpx', version='1.1', creator='Holo-Map',
                                       xmlns='http://www.topografix.com/GPX/1/1')
            segment = ElementTree.SubElement(ElementTree.SubElement(root, 'trk'), 'trkseg')
            with path.open(encoding='ascii', errors='replace', newline='') as journal:
                for line in journal:
                    if not line.endswith('\n'):
                        continue
                    row = next(csv.reader([line]))
                    if len(row) != 3:
                        continue
                    timestamp, lat, lon = row
                    point = ElementTree.SubElement(segment, 'trkpt', lat=lat, lon=lon)
                    ElementTree.SubElement(point, 'time').text = timestamp.replace('+00:00', 'Z')
            response = connection.respond(HTTPStatus.OK, ElementTree.tostring(root, encoding='unicode'))
            response.headers['Content-Type'] = 'application/gpx+xml'
            response.headers['Content-Disposition'] = f'attachment; filename="trip-{path.stem}.gpx"'
        else:
            return None
        response.headers['Cache-Control'] = 'no-store'
        return response
