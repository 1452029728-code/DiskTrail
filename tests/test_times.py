"""Regression tests for Windows file times, using only synthetic metadata."""
import datetime
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import server
import worker


class TimeTests(unittest.TestCase):
    def test_lossless_index(self):
        values = [-11644473600000000000, -(2**63)-1, -(2**63), 0,
                  2**63-1, 2**63, 253402300799000000000]
        entries = [(f'{i}.txt', i, 0, t, t) for i, t in enumerate(values)]
        listing = [([(r'X:\samples', entries)], [])]
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        with patch.object(worker, 'walk', return_value=listing), patch.object(worker, 'emit'):
            worker.build(db, 'X:')
        rows = db.execute('select t,c,mt_ns,ct_ns from f order by rowid').fetchall()
        self.assertEqual(len(rows), len(values))
        for t, (m, c, mt, ct) in zip(values, rows):
            self.assertEqual((int(mt), int(ct)), (t, t))
            self.assertEqual((m, c), (t // 10**9,) * 2)
            self.assertTrue(server.csv_time(m))

    def test_early_dates(self):
        self.assertLess(server.day_start(datetime.datetime(1652, 1, 1)), 0)
        self.assertIn('1652', server.csv_time(-10011918759))


if __name__ == '__main__':
    unittest.main()
