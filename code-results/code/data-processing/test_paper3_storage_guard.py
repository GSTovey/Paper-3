"""Check storage observations and resumed capture startup."""
import unittest
from unittest.mock import patch

import paper3_storage_guard as storage


class StorageMonitorTests(unittest.TestCase):
    def test_usage_above_previous_budgets_allows_capture(self):
        for used in [90_000_000_001, 100_000_000_001, 150_000_000_000]:
            with self.subTest(used=used), patch.object(
                storage.subprocess, 'check_output', return_value=f'{used}\t/capture\n'
            ):
                snapshot = storage.measure()
            self.assertEqual(snapshot['allocated_bytes'], used)
            self.assertFalse(snapshot['blocked'])
            self.assertIsNone(snapshot['limit_bytes'])
            self.assertIsNone(snapshot['requested_absolute_max_bytes'])

    def test_startup_check_refreshes_previously_blocked_snapshot(self):
        snapshot = {'blocked': False, 'mode': 'observe_only'}
        with patch('sys.argv', ['storage-monitor', '--check']), \
             patch.object(storage, 'measure', return_value=snapshot), \
             patch.object(storage, 'save') as save, \
             patch('builtins.print'):
            storage.main()
        save.assert_called_once_with(snapshot)


if __name__ == '__main__':
    unittest.main()
