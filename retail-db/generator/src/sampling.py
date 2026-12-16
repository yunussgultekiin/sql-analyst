from collections.abc import Mapping
from dataclasses import dataclass, fields
from typing import Any
import numpy as np
from numpy.random import Generator, SeedSequence, default_rng

FAKER_SEED_FIELD = "faker_seed"
FAKER_SEED_WORDS = 1

@dataclass(frozen=True)
class RandomStreams:
    catalog: Generator
    customers: Generator
    traffic: Generator
    baskets: Generator
    payments: Generator
    returns: Generator
    anomalies: Generator
    faker_seed: int

    @classmethod
    def from_seed(cls, seed: int) -> RandomStreams:
        sequence = SeedSequence(seed)
        stream_count = len([field for field in fields(cls) if field.name != FAKER_SEED_FIELD])
        generators = [default_rng(child) for child in sequence.spawn(stream_count)]
        return cls(*generators, faker_seed=int(sequence.generate_state(FAKER_SEED_WORDS)[0]))

def weighted_choice(rng: Generator, weights: Mapping[Any, float], size: int | None = None) -> Any:
    return rng.choice(list(weights), size=size, p=list(weights.values()))

def weighted_index(rng: Generator, cumulative: np.ndarray) -> int:
    return int(np.searchsorted(cumulative, rng.random() * cumulative[-1], side="right"))
