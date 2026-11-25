"""Prevent HTTP success alone from admitting invalid controlled workloads."""
import json
import unittest
from unittest.mock import patch

import paper3_workload_client as client


class WorkloadValidationTests(unittest.TestCase):
    def test_corrupt_complete_download_rejected(self):
        response = {'application_ok':True,'status':200,'body_bytes':10485760,'sha256':'incorrect'}
        with patch.object(client,'fetch',return_value=(response,b'')):
            result = client.execute(21080,'unused',{'workload':'W3','target_content_sha256':'correct'})
        self.assertFalse(result['application_ok'])

    def test_truncated_range_rejected(self):
        response = {'application_ok':True,'status':206,'body_bytes':100}
        with patch.object(client,'fetch',side_effect=lambda *args,**kwargs:(dict(response),b'')), patch.object(client.time,'sleep'):
            result = client.execute(21080,'unused',{'workload':'W5'})
        self.assertFalse(result['application_ok'])
        self.assertEqual(result['request_count'],60)

    def test_single_document_is_not_a_multiresource_success(self):
        response = {'application_ok':True,'status':200,'url':'https://site.example/'}
        with patch.object(client,'fetch',return_value=(response,b'<html></html>')):
            result = client.execute(21080,'https://site.example/',{'workload':'W2'})
        self.assertFalse(result['application_ok'])

    def test_wrong_proxy_identity_rejected(self):
        response = {'application_ok':True,'status':200}
        body = json.dumps({'IsTor':False,'IP':'192.0.2.1'}).encode()
        with patch.object(client,'fetch',return_value=(response,body)):
            result = client.execute(21080,'unused',{'workload':'probe','expected_tor':False,'expected_exit_ip':'192.0.2.2'})
        self.assertFalse(result['application_ok'])


if __name__=='__main__':
    unittest.main()
