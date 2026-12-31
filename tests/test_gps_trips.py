import unittest
import re

from gps_trips import parse_fix


def checksum(body):
    value = 0
    for char in body:
        value ^= ord(char)
    return f'${body}*{value:02X}'


def gga(lat='4807.038', ns='N', lon='01131.000', ew='E', quality='1'):
    return checksum(f'GPGGA,123519,{lat},{ns},{lon},{ew},{quality},08,0.9,545.4,M,46.9,M,,')


def rmc(status='A', lat='4807.038', ns='N', lon='01131.000', ew='E', speed='22.4', course='84.4'):
    return checksum(f'GPRMC,123519,{status},{lat},{ns},{lon},{ew},{speed},{course},230394,003.1,W')


class ParseFixTests(unittest.TestCase):

    def test_valid_gga_returns_decimal_coordinates(self):
        result = parse_fix(gga())
        self.assertIsNotNone(result)
        self.assertAlmostEqual(result[0], 48.1173, places=6)
        self.assertAlmostEqual(result[1], 11.516667, places=6)

    def test_valid_rmc_returns_decimal_coordinates(self):
        result = parse_fix(rmc())
        self.assertIsNotNone(result)
        self.assertAlmostEqual(result[0], 48.1173, places=6)
        self.assertAlmostEqual(result[1], 11.516667, places=6)

    def test_bad_checksum_is_rejected(self):
        valid = gga()
        self.assertIsNone(parse_fix(valid[:-2] + '00'))
        self.assertIsNone(parse_fix(valid.split('*')[0] + '*GG'))
        self.assertIsNone(parse_fix(valid.split('*')[0] + '*470'))

    def test_gga_without_fix_is_rejected(self):
        for quality in ['0', '', '9']:
            self.assertIsNone(parse_fix(gga(quality=quality)))

    def test_rmc_without_fix_is_rejected(self):
        self.assertIsNone(parse_fix(rmc(status='V')))

    def test_garbage_input_is_rejected(self):
        for line in ['not NMEA', '', '$GPGGA', '$GPGGA,123519,4807.038,N,01131.000,E,1']:
            self.assertIsNone(parse_fix(line))

    def test_southern_western_coordinates_are_negative(self):
        result = parse_fix(gga('4807.038', 'S', '01131.000', 'W'))
        self.assertIsNotNone(result)
        self.assertLess(result[0], 0)
        self.assertLess(result[1], 0)

    def test_out_of_range_coordinates_are_rejected(self):
        self.assertIsNone(parse_fix(gga('9100.000', 'N')))
        self.assertIsNone(parse_fix(gga('4807.038', 'N', '18100.000', 'E')))
        self.assertIsNone(parse_fix(gga('4807.038', 'N', '01160.000', 'E')))

    def test_invalid_direction_is_rejected(self):
        self.assertIsNone(parse_fix(gga('4807.038', 'X')))
        self.assertIsNone(parse_fix(gga('4807.038', 'N', '01131.000', 'X')))


if __name__ == '__main__':
    unittest.main()
