"""Explicit local measurements; no live providers or synthetic speed claims."""
import importlib.metadata
import platform
from statistics import median
from time import perf_counter
import tracemalloc

from t1fx.pipeline import _code_hash
from t1fx.workflow import dataset_catalog_entry, dataset_scenarios


def benchmark_dataset(root, dataset_id, repeats=3):
    if not 1 <= repeats <= 10:
        raise ValueError('Use 1–10 measured repeats')
    results = {}
    def measure(name, function):
        samples = []
        peaks = []
        for _ in range(repeats):
            tracemalloc.start()
            started = perf_counter()
            try:
                function()
                samples.append(perf_counter()-started)
                peaks.append(tracemalloc.get_traced_memory()[1])
            finally:
                tracemalloc.stop()
        results[name] = {'first_seconds': samples[0], 'subsequent_seconds': samples[1:],
                         'median_seconds': median(samples), 'peak_python_bytes': max(peaks)}
    measure('dataset_catalog', lambda: dataset_catalog_entry(root, dataset_id))
    measure('eligibility_dataset_read', lambda: dataset_scenarios(root, dataset_id))
    entry = dataset_catalog_entry(root, dataset_id)
    return {'dataset_id': dataset_id, 'trade_count': entry['summary']['trade_count'],
            'measurements': results, 'code_hash': _code_hash(),
            'environment': {'python': platform.python_version(), 'platform': platform.platform(),
                'packages': {p: importlib.metadata.version(p) for p in ('numpy','scipy','pydantic')}},
            'limitations': ['Run in a fresh CLI process for cold application caches; OS disk caches are not flushed.',
                'tracemalloc measures Python allocations, not total native solver or process RSS.',
                'Instrumentation overhead is included; results apply to this machine and dataset only.']}
