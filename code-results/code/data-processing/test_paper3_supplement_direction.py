"""Regression checks for the corrected client endpoint and warmup exclusion."""
from pathlib import Path
import unittest
from unittest.mock import patch

import paper3_supplement_capture as capture


def packet(source='192.168.34.15', destination='216.128.147.81', transport='tcp',
           epoch='100', stream='0', syn='1', ack='0', hello='', opaque='', lengths=''):
    return '\t'.join([epoch, source, destination,
                      '40000' if transport=='tcp' else '', '10110' if transport=='tcp' else '',
                      '40000' if transport=='udp' else '', '10113' if transport=='udp' else '',
                      stream if transport=='tcp' else '', stream if transport=='udp' else '',
                      syn, ack, '20' if transport=='tcp' else '', '30' if transport=='udp' else '',
                      '', opaque, lengths, '1' if transport=='udp' else '', hello])+'\n'


class DirectionTests(unittest.TestCase):
    def inspect(self, content, port=10110, result=None):
        with patch.object(capture.sp, 'check_output', return_value=content):
            return capture.inspect_outer(Path('fixture.pcap'), port, result or {})

    def test_initial_client_syn_is_up(self):
        result = self.inspect(packet(hello='1'))
        flow = result['connections']['tcp:0']
        self.assertEqual(flow['first_syn_direction'], 'up')
        self.assertEqual(result['observable_family'], 'tcp_tls_visible')

    def test_reversed_initiator_rejected(self):
        with self.assertRaisesRegex(RuntimeError, 'first initiating SYN'):
            self.inspect(packet(source='216.128.147.81', destination='192.168.34.15'))

    def test_udp_client_datagram_direction(self):
        result = self.inspect(packet(transport='udp', syn='', ack=''), port=10113)
        self.assertEqual(result['connections']['udp:0']['first_client_datagram_direction'], 'up')
        self.assertEqual(result['observable_family'], 'udp_quic_visible')

    def test_unregistered_endpoint_rejected(self):
        with self.assertRaisesRegex(RuntimeError, 'registered client endpoint'):
            self.inspect(packet(source='192.0.2.1'))

    def test_warmup_requires_a_new_target_connection(self):
        with self.assertRaisesRegex(RuntimeError, 'no new target connection'):
            self.inspect(packet(epoch='100'), result={'phases':{'warmup_closed':110}})

    def test_tls13_opaque_record_lengths_preserved(self):
        result = self.inspect(packet(opaque='23', lengths='1217,1350', hello='1'))
        self.assertEqual(result['connections']['tcp:0']['up_tls_application_record_lengths'], [1217,1350])

    def test_application_record_alone_does_not_establish_tls_family(self):
        result = self.inspect(packet(opaque='23', lengths='600'), port=10080)
        self.assertEqual(result['observable_family'], 'tcp_opaque')


if __name__=='__main__':
    unittest.main()
