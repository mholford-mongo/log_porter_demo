import datetime
import json
import time
import unittest

from log_porter.utils import datetime_epoch, local_ts_to_utc, gunzip
from log_porter.transformers import transform_log_lines

EXPECTED_TRANSFORMED_LOG = [
    {
        'LogId': 'h1__id123__2024-01-01T12:34:56.789+00:00',
        'Hostname': 'h1',
        'Severity': 'I',
        'Component': 'NETWORK',
        'Message': 'Hello friend',
        "Timestamp": "2024-01-01T12:34:56.789+00:00",
        'LogTypeId': 'id123',
        "Link": "https://wf24blob.blob.core.windows.net/mongod/h1__id123__2024-01-01T12:34:56.789+00:00"
    },
    {
        'LogId': 'h1__id234__2024-01-02T12:34:56.789+00:00',
        'Hostname': 'h1',
        'Severity': 'W',
        'Component': 'SHARDING',
        'Message': 'Look out there',
        "Timestamp": "2024-01-02T12:34:56.789+00:00",
        'LogTypeId': 'id234',
        "Link": "https://wf24blob.blob.core.windows.net/mongod/h1__id234__2024-01-02T12:34:56.789+00:00"
    }
]

RAW_LOG = [
    {
        "t": {
            "$date": "20240101T123456.789+00:00",
        },
        "s": "I",
        "c": "NETWORK",
        "msg": "Hello friend",
        "id": "id123",
        "other": {
            "stanzas": []
        }
    },
    {
        "t": {
            "$date": "20240102T123456.789+00:00",
        },
        "s": "W",
        "c": "SHARDING",
        "msg": "Look out there",
        "id": "id123",
        "different": {
            "stanzas": {
                "nesting": []
            }
        }
    }
]


class WFLAUtilsTest(unittest.TestCase):
    def test_datetime_epoch(self):
        ts = datetime.datetime(year=2024, month=5, day=1, hour=12, minute=34, second=45)
        self.assertEqual(1714592085, datetime_epoch(ts))

    def test_local_ts_to_utc(self):
        # Num seconds Local (end-user) timezone is from UTC
        if time.localtime().tm_isdst == 0:
            utc_offset = time.timezone
            ts = datetime.datetime(year=2024, month=2, day=11, hour=12, minute=34, second=45)
        else:
            utc_offset = time.altzone
            ts = datetime.datetime(year=2024, month=3, day=11, hour=12, minute=34, second=45)

        utc_ts = local_ts_to_utc(ts)
        self.assertEqual(datetime.timezone.utc, utc_ts.tzinfo)
        # Strip the TZ from the UTC timestamp so we can compare offset
        utc_ts_local = utc_ts.replace(tzinfo=None)
        delta = utc_ts_local - ts
        self.assertEqual(delta.total_seconds(), utc_offset)

    def test_gunzip(self):
        gzip_file = "resources/test_file.gz"
        output_file = "resources/test_file"
        self.assertTrue(gunzip(gzip_file, output_file))
        with open(output_file) as f:
            content = f.readlines()
        self.assertEqual(2, len(content))
        self.assertEqual('test\n', content[0])
        self.assertEqual('file\n', content[1])

        try:
            gunzip('abc', 'cde')
        except ValueError as e:
            self.assertEquals('Error gunzipping file: abc', e.args[0])

    # def test_transform_log_lines(self):
    #     self.maxDiff = None
    #     log_info = ('h1', 'mongod', 'resources/bogus_log.log')
    #     transformed_entries = transform_log_lines(log_info)
    #     self.assertEqual(1, len(transformed_entries))
    #     self.assertIn('mongod', transformed_entries)
    #     for i, te in enumerate(transformed_entries['mongod']):
    #         ji = json.dumps(te)
    #         ete = EXPECTED_TRANSFORMED_LOG[i]
    #         jei = json.dumps(ete)
    #         self.assertEqual(ji, jei)
    #
    # def test_wfla_types(self):
    #     Trivially mark types as covered
        # import wfla_py.wfla_types
        # self.assertTrue(True)
