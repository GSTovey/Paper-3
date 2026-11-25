import unittest
import numpy as np
from m1_supported_tail import PureEnvironmentSampler
from test_m1_stratified_tail import StratifiedTailTests
class SupportedEnvironments(unittest.TestCase):
    def test_six_available_environments_keep_32_each(self):
        flows = [dict(carrier_id=str(i),workload_type="W4",workload_variant="ny_fixed",condition="pure")
                 for i in range(6) for j in range(40)]
        sampler=PureEnvironmentSampler(flows,list(range(len(flows))),np.ones(len(flows)),seed=42)
        keys, ids=sampler.sample()
        self.assertEqual(len(set(keys)),6)
        self.assertEqual(ids.shape,(6,32))
        self.assertTrue(all(len(set(row))==32 for row in ids))
    def test_no_pure_support_is_rejected(self):
        with self.assertRaises(ValueError):
            PureEnvironmentSampler([],[],np.array([]),seed=42)
if __name__ == "__main__":unittest.main()
