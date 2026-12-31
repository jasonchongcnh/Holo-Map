import contextlib
import io
import unittest
from unittest.mock import patch

from uart_nmea_bridge import LineFramer, mqtt_lines, parse_args


class LineFramerTests(unittest.TestCase):
    def test_uart_timeout_keeps_partial_sentence(self):
        framer = LineFramer()
        self.assertEqual(framer.feed(b'$GPGGA,123'), [])
        self.assertEqual(framer.feed(b''), [])
        self.assertEqual(framer.feed(b'4*00\r\n'), ['$GPGGA,1234*00'])

    def test_multiple_lines_and_non_nmea(self):
        self.assertEqual(LineFramer().feed(b'boot\r\n$GPRMC,a\n!AIVDM,b\n'), ['$GPRMC,a', '!AIVDM,b'])

    def test_oversize_and_non_ascii_frames_are_discarded(self):
        framer = LineFramer(max_length=8)
        self.assertEqual(framer.feed(b'$123456789'), [])
        self.assertEqual(framer.feed(b'ignored\n$OK\n$bad\xff\n'), ['$OK'])
        self.assertEqual(len(framer.buffer), 0)


class MqttLinesTests(unittest.TestCase):
    def test_payload_is_split_into_nmea_lines(self):
        payload = b'$GPGGA,123519,4807.038,N*00\r\nnoise\r\n$GPRMC,123519,A*11\n!AIVDM,1,1,,B*00\n'
        self.assertEqual(
            mqtt_lines(payload),
            ['$GPGGA,123519,4807.038,N*00', '$GPRMC,123519,A*11', '!AIVDM,1,1,,B*00'],
        )

    def test_non_nmea_binary_and_oversized_payloads_are_dropped(self):
        self.assertEqual(mqtt_lines(b'hello world'), [])
        self.assertEqual(mqtt_lines(b'$GPGGA,\xff*00'), [])
        self.assertEqual(mqtt_lines(b'$' + b'A' * 4096), [])
        self.assertEqual(mqtt_lines(b''), [])
        self.assertEqual(mqtt_lines(None), [])


class ArgumentTests(unittest.TestCase):
    def test_mqtt_port_must_be_in_range(self):
        for value in ('0', '65536', 'abc'):
            with patch('sys.argv', ['bridge', '--mqtt-port', value]), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    parse_args()
        with patch('sys.argv', ['bridge', '--mqtt-port', '8883']):
            self.assertEqual(parse_args().mqtt_port, 8883)


if __name__ == '__main__':
    unittest.main()
