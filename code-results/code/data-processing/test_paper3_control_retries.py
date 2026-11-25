"""Transient control failures must not stop a lane or weaken capture checks."""
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import paper3_regional_capture as capture


class ControlRetryTests(unittest.TestCase):
    def setUp(self):
        port = patch.object(capture,'CONTROL_SSH_PORT',22)
        port.start()
        self.addCleanup(port.stop)

    def test_temporary_timeout_retried(self):
        timeout = subprocess.TimeoutExpired(['ssh'],45)
        success = subprocess.CompletedProcess(['ssh'],0,stdout=b'{"ok":true}',stderr=b'')
        with patch.object(capture.sp,'run',side_effect=[timeout,success]) as run, \
             patch.object(capture,'journal') as journal, patch.object(Path,'mkdir'), \
             patch.object(capture.time,'sleep'):
            result = capture.remote('read metadata')
        self.assertEqual(result,b'{"ok":true}')
        self.assertEqual(run.call_count,2)
        self.assertEqual(journal.call_count,1)

    def test_remote_program_error_not_retried(self):
        error = subprocess.CalledProcessError(1,['ssh'],stderr=b'configuration mismatch')
        with patch.object(capture.sp,'run',side_effect=error) as run:
            with self.assertRaises(subprocess.CalledProcessError):
                capture.remote('read metadata')
        self.assertEqual(run.call_count,1)

    def test_repeated_timeouts_bounded(self):
        with patch.object(capture.sp,'run',side_effect=subprocess.TimeoutExpired(['ssh'],45)) as run, \
             patch.object(capture,'journal'), patch.object(Path,'mkdir'), patch.object(capture.time,'sleep'):
            with self.assertRaisesRegex(RuntimeError,'three attempts'):
                capture.remote('read metadata')
        self.assertEqual(run.call_count,3)
        self.assertEqual([call.args[0][call.args[0].index('-p')+1] for call in run.call_args_list],
                         ['22','2222','22'])

    def test_working_alternate_port_reused(self):
        timeout = subprocess.TimeoutExpired(['ssh'],45)
        success = subprocess.CompletedProcess(['ssh'],0,stdout=b'{}',stderr=b'')
        with patch.object(capture.sp,'run',side_effect=[timeout,success,success]) as run, \
             patch.object(capture,'journal'),patch.object(Path,'mkdir'),patch.object(capture.time,'sleep'):
            capture.remote('read metadata')
            capture.remote('read metadata again')
        ports=[call.args[0][call.args[0].index('-p')+1] for call in run.call_args_list]
        self.assertEqual(ports,['22','2222','2222'])


if __name__=='__main__':
    unittest.main()
