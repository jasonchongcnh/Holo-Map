import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from xml.etree import ElementTree

from gps_trips import TripRecorder

BOOT_ID = "12345678-1234-1234-1234-123456789abc"
OTHER_ID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
GPX_NS = "{http://www.topografix.com/GPX/1/1}"


def checksum_sentence(body):
    value = 0
    for char in body:
        value ^= ord(char)
    return f"${body}*{value:02X}"


def gga(lat="4807.038"):
    return checksum_sentence(f"GPGGA,123519,{lat},N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,")


class FakeConnection:
    def respond(self, status, body):
        return SimpleNamespace(status=status, body=body, headers={})


class Clock:
    current = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)

    @classmethod
    def now(cls, tz=None):
        return cls.current


class TripRecorderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        Clock.current = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)

    def test_records_one_fix_per_second_in_decimal_degrees(self):
        recorder = TripRecorder(self.directory, boot_id=BOOT_ID)
        with patch("gps_trips.datetime", Clock):
            recorder.record(gga())
            recorder.record(gga(lat="4807.040"))  # same second: skipped
            Clock.current += timedelta(seconds=1)
            recorder.record(gga(lat="4807.040"))
        self.assertEqual(
            recorder.path.read_bytes().decode("ascii").splitlines(),
            [
                "2026-01-02T03:04:05+00:00,48.11730000,11.51666667",
                "2026-01-02T03:04:06+00:00,48.11733333,11.51666667",
            ],
        )

    def test_invalid_or_unchecksummed_lines_are_not_recorded(self):
        recorder = TripRecorder(self.directory, boot_id=BOOT_ID)
        with patch("gps_trips.datetime", Clock):
            recorder.record("not NMEA")
            recorder.record("$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,")
            recorder.record(gga()[:-2] + "00")
        self.assertFalse(recorder.path.exists())

    def test_truncated_trailing_line_is_repaired_before_appending(self):
        recorder = TripRecorder(self.directory, boot_id=BOOT_ID)
        recorder.path.write_bytes(
            b"2026-01-02T03:04:01+00:00,48.11730000,11.51666667\n"
            b"2026-01-02T03:04:02+00:00,48.1173"
        )
        with patch("gps_trips.datetime", Clock):
            recorder.record(gga(lat="4807.040"))
        lines = recorder.path.read_bytes().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].endswith(b"11.51666667"))
        self.assertEqual(lines[1], b"2026-01-02T03:04:05+00:00,48.11733333,11.51666667")

    def test_existing_trips_and_current_trip_are_listed_and_exported(self):
        recorder = TripRecorder(self.directory, boot_id=BOOT_ID)
        recorder.path.write_bytes(
            b"2026-01-02T03:04:05+00:00,48.11730000,11.51666667\n"
            b"2026-01-02T03:04:06+00:00,48.11740000,11.51666667\n"
        )
        (self.directory / f"{OTHER_ID}.csv").write_bytes(
            b"2026-01-01T00:00:00+00:00,1.00000000,2.00000000\n"
            b"2026-01-01T00:00:01+00:00,1.00010000,2.00000000\n"
            b"2026-01-01T00:00:02+00:00,1.000"  # interrupted final write
        )
        (self.directory / "notes.csv").write_bytes(b"ignored\n")

        listing = recorder.response(FakeConnection(), SimpleNamespace(path="/trips"))
        self.assertEqual(listing.status, HTTPStatus.OK)
        self.assertEqual(listing.headers["Content-Type"], "text/html; charset=utf-8")
        self.assertIn(f'href="/trips/{BOOT_ID}.gpx"', listing.body)
        self.assertIn(f'href="/trips/{OTHER_ID}.gpx"', listing.body)
        self.assertIn("（本次開機）", listing.body)
        self.assertNotIn("notes", listing.body)

        gpx = recorder.response(FakeConnection(), SimpleNamespace(path=f"/trips/{OTHER_ID}.gpx"))
        self.assertEqual(gpx.status, HTTPStatus.OK)
        self.assertEqual(gpx.headers["Content-Type"], "application/gpx+xml")
        self.assertEqual(gpx.headers["Content-Disposition"], f'attachment; filename="trip-{OTHER_ID}.gpx"')
        root = ElementTree.fromstring(gpx.body)
        points = root.findall(f".//{GPX_NS}trkpt")
        self.assertEqual(
            [(point.get("lat"), point.get("lon")) for point in points],
            [("1.00000000", "2.00000000"), ("1.00010000", "2.00000000")],
        )
        self.assertEqual(root.find(f".//{GPX_NS}time").text, "2026-01-01T00:00:00Z")

    def test_unknown_or_malformed_trip_paths_are_not_served(self):
        recorder = TripRecorder(self.directory, boot_id=BOOT_ID)
        for path in ("/trips/not-a-trip.gpx", f"/trips/{'0' * 36}.gpx", "/trips/../etc/passwd"):
            response = recorder.response(FakeConnection(), SimpleNamespace(path=path))
            self.assertEqual(response.status, HTTPStatus.NOT_FOUND, path)
        self.assertIsNone(recorder.response(FakeConnection(), SimpleNamespace(path="/other")))


if __name__ == "__main__":
    unittest.main()
