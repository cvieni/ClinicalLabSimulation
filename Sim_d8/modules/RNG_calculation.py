import zlib
import numpy as np


class VectorizedRngStream:
    """Lightweight per-specimen RNG backed by vectorized NumPy blocks (preserves CRN per spec_id)."""
    __slots__ = ("_buf", "_idx", "_seed", "arrival_time")

    def __init__(self, buf: np.ndarray, seed: int):
        self._buf = buf
        self._idx = 0
        self._seed = seed
        self.arrival_time = None

    def random(self) -> float:
        i = self._idx
        if i < len(self._buf):
            self._idx = i + 1
            return float(self._buf[i])
        # Fallback if a rare specimen needs >16 draws
        self._seed = (self._seed * 6364136223846793005 + 1442695040888963407) & 0xFFFFFFFFFFFFFFFF
        return (self._seed >> 11) * (1.0 / 9007199254740992.0)

    def uniform(self, a: float, b: float) -> float:
        return a + (b - a) * self.random()

    def randint(self, a: int, b: int) -> int:
        return a + int(self.random() * (b - a + 1))
    
    def gauss(self, mu: float, sigma: float) -> float:
        u1 = max(self.random(), 1e-12)
        u2 = self.random()
        z = np.sqrt(-2.0 * np.log(u1)) * np.cos(2.0 * np.pi * u2)
        return float(mu + sigma * z)

    normalvariate = gauss

    def lognormal(self, mu: float, sigma: float) -> float:
            return float(np.exp(self.gauss(mu, sigma)))

    lognormvariate = lognormal

    def expovariate(self, lambd: float) -> float:
        return float(-np.log(max(1.0 - self.random(), 1e-12)) / lambd)

    def choice(self, seq):
        return seq[int(self.random() * len(seq))]


class SpecRng:
    """Drop-in replacement for _SpecRng using pre-allocated vectorized NumPy blocks."""
    __slots__ = ("py", "np", "arrival_time")
    _DRAWS_PER_SPEC = 16
    _BATCH_SPECS = 2048
    _pools: dict = {}

    @classmethod
    def clear_pools(cls):
        cls._pools.clear()

    @classmethod
    def _get_stream(cls, run_seed, spec_type, spec_id, stream_tag="main", draws_per_spec=16):
        pool_key = (run_seed, spec_type, stream_tag)
        pool = cls._pools.get(pool_key)
        if pool is None:
            seed_int = zlib.crc32(f"{run_seed}:{spec_type}:{stream_tag}".encode("utf-8"))
            pool = {"gen": np.random.default_rng(seed_int), "blocks": [], "idx_map": {}}
            cls._pools[pool_key] = pool

        idx_map = pool["idx_map"]
        seq_id = idx_map.get(spec_id)
        if seq_id is None:
            seq_id = len(idx_map)
            idx_map[spec_id] = seq_id

        block_idx = seq_id // cls._BATCH_SPECS
        offset = (seq_id % cls._BATCH_SPECS) * draws_per_spec
        blocks = pool["blocks"]
        while len(blocks) <= block_idx:
            blocks.append(pool["gen"].random((cls._BATCH_SPECS * draws_per_spec,)))

        seed_fallback = zlib.crc32(f"{run_seed}:{spec_type}:{spec_id}:{stream_tag}".encode("utf-8"))
        return _VectorizedRngStream(blocks[block_idx][offset : offset + draws_per_spec], seed_fallback)

    def __init__(self, env, spec_type, spec_id):
        stream = self._get_stream(env.run_seed, spec_type, spec_id, "main", self._DRAWS_PER_SPEC)
        self.py = stream
        self.np = stream
        self.arrival_time = None

    @classmethod
    def priority_stream(cls, env, spec_type, spec_id):
        return cls._get_stream(env.run_seed, spec_type, spec_id, "priority", 2)
