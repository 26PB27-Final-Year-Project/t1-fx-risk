"""Measured local performance; optional training can require historical FX data."""
import importlib.metadata
import platform
from statistics import median
from time import perf_counter
import tracemalloc

from t1fx.pipeline import _code_hash
from t1fx.workflow import dataset_catalog_entry, dataset_scenarios


def peak_process_rss():
    """Kernel high-water RSS includes native allocations, unlike tracemalloc."""
    try:
        import resource
    except ImportError:
        return {'bytes': None, 'status': 'UNAVAILABLE_ON_THIS_PLATFORM'}
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return {'bytes': int(peak if platform.system() == 'Darwin' else peak*1024),
            'status': 'PROCESS_LIFETIME_HIGH_WATER'}


def benchmark_dataset(root, dataset_id, repeats=3, *, profile_training=False):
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
    training = {}
    if profile_training:
        from t1fx.generation import FX_CACHE
        from t1fx.timing import train_timing
        from t1fx.training import train_model
        token = FX_CACHE.set(root/'fx_cache')
        try:
            for name, function, key in (('timing', train_timing, 'timing_model_id'),
                                        ('risk', train_model, 'model_id')):
                started = perf_counter()
                result = function(root, dataset_id)
                training[name] = {'seconds': perf_counter()-started, 'model_id': result[key],
                                  'process_peak_rss': peak_process_rss()}
        finally:
            FX_CACHE.reset(token)
    entry = dataset_catalog_entry(root, dataset_id)
    return {'dataset_id': dataset_id, 'trade_count': entry['summary']['trade_count'],
            'measurements': results, 'training': training,
            'process_peak_rss': peak_process_rss(), 'code_hash': _code_hash(),
            'environment': {'python': platform.python_version(), 'platform': platform.platform(),
                'packages': {p: importlib.metadata.version(p) for p in ('numpy','scipy','pydantic')}},
            'limitations': ['Run in a fresh CLI process for cold application caches; OS disk caches are not flushed.',
                'tracemalloc measures Python allocations. Separate kernel RSS includes native allocations and is a process-lifetime high-water mark.',
                'RSS is available on macOS/Linux; unavailable platforms report null, never a fabricated value.',
                'Training is opt-in, publishes immutable models and may need historical FX quotes for the frozen stress evaluation.',
                'Instrumentation overhead is included; results apply to this machine and dataset only.']}
