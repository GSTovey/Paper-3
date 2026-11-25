"""Use every available training environment when fewer than eight exist."""
from m1_environment_tail import *
from m1_environment_tail import PureEnvironmentSampler as RegisteredSampler
class PureEnvironmentSampler(RegisteredSampler):
    def __init__(self, flows, train, lengths, seed, environment_count=8, flows_per_environment=32):
        available = {environment_ids((flows[index],))[0] for index in train
                     if flows[index]["condition"] == "pure" and lengths[index] > 0}
        super().__init__(flows, train, lengths, seed,
                         environment_count=min(environment_count, len(available)),
                         flows_per_environment=flows_per_environment)
