"""Measured local performance; optional training can require historical FX data."""

import importlib.metadata
import platform
import ctypes
from statistics import median
from time import perf_counter

from t1fx.pipeline import _code_hash
from t1fx.workflow import dataset_catalog_entry, dataset_scenarios


def peak_process_rss():
    """Kernel high-water RSS includes native allocations, unlike tracemalloc."""
    if platform.system() == "Windows":
        class ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("page_fault_count", ctypes.c_ulong),
                ("peak_working_set_size", ctypes.c_size_t),
                ("working_set_size", ctypes.c_size_t),
                ("quota_peak_paged_pool_usage", ctypes.c_size_t),
                ("quota_paged_pool_usage", ctypes.c_size_t),
                ("quota_peak_non_paged_pool_usage", ctypes.c_size_t),
                ("quota_non_paged_pool_usage", ctypes.c_size_t),
                ("pagefile_usage", ctypes.c_size_t),
                ("peak_pagefile_usage", ctypes.c_size_t),
            ]

        counters = ProcessMemoryCounters()
        counters.cb = ctypes.c_ulong(ctypes.sizeof(counters))
        ok = ctypes.WinDLL("psapi").GetProcessMemoryInfo(
            ctypes.WinDLL("kernel32").GetCurrentProcess(), ctypes.byref(counters), counters.cb
        )
        if ok:
            return {
                "bytes": int(counters.peak_working_set_size),
                "status": "PROCESS_LIFETIME_HIGH_WATER",
            }
        return {"bytes": None, "status": "UNAVAILABLE_ON_THIS_PLATFORM"}
    try:
        import resource
    except ImportError:
        return {"bytes": None, "status": "UNAVAILABLE_ON_THIS_PLATFORM"}
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return {
        "bytes": int(peak if platform.system() == "Darwin" else peak * 1024),
        "status": "PROCESS_LIFETIME_HIGH_WATER",
    }


def benchmark_dataset(root, dataset_id, repeats=3, *, profile_training=False):
    if not 1 <= repeats <= 10:
        raise ValueError("Use 1–10 measured repeats")
    results = {}

    def measure(name, function):
        samples = []
        for _ in range(repeats):
            started = perf_counter()
            function()
            samples.append(perf_counter() - started)
        results[name] = {
            "first_seconds": samples[0],
            "subsequent_seconds": samples[1:],
            "median_seconds": median(samples),
            "process_peak_rss": peak_process_rss(),
        }

    measure("dataset_catalog", lambda: dataset_catalog_entry(root, dataset_id))
    measure("eligibility_dataset_read", lambda: dataset_scenarios(root, dataset_id))
    training = {}
    if profile_training:
        from t1fx.generation import FX_CACHE
        from t1fx.timing import train_timing
        from t1fx.training import train_model

        token = FX_CACHE.set(root / "fx_cache")
        try:
            for name, function, key in (
                ("timing", train_timing, "timing_model_id"),
                ("risk", train_model, "model_id"),
            ):
                started = perf_counter()
                result = function(root, dataset_id)
                training[name] = {
                    "seconds": perf_counter() - started,
                    "model_id": result[key],
                    "process_peak_rss": peak_process_rss(),
                }
        finally:
            FX_CACHE.reset(token)
    entry = dataset_catalog_entry(root, dataset_id)
    return {
        "dataset_id": dataset_id,
        "trade_count": entry["summary"]["trade_count"],
        "measurements": results,
        "training": training,
        "process_peak_rss": peak_process_rss(),
        "code_hash": _code_hash(),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "packages": {p: importlib.metadata.version(p) for p in ("numpy", "scipy", "pydantic")},
        },
        "limitations": [
            "Run in a fresh CLI process for cold application caches; OS disk caches are not flushed.",
            "Kernel RSS is a process-lifetime high-water mark and includes native allocations.",
            "RSS is available on Windows, macOS, and Linux where the operating system exposes it; unavailable platforms report null, never a fabricated value.",
            "Training is opt-in, publishes immutable models and may need historical FX quotes for the frozen stress evaluation.",
            "Timing includes normal execution without allocation tracing; results apply to this machine and dataset only.",
        ],
    }
