"""Reproduce: accessing ``Dataset.chunks`` on a zarr-backed, non-dask dataset
loads the whole array into memory (GH issue "Accessing chunks on zarr backed
xarray seems to load entire array into memory").

Scenario: a zarr array is opened lazily with ``chunks=None`` (no dask), exactly
like ``ds = xr.open_dataset(url, engine='zarr')`` in the issue, so
``ds.chunks`` should just report "no dask chunks" by inspecting metadata.
Instead, ``get_chunksizes`` does ``hasattr(v.data, "chunks")``, which triggers
``Variable.data`` -> ``Variable.values`` -> ``np.asarray`` on the lazy
``MemoryCachedArray`` and reads *every* chunk of the store.

A dict-backed zarr store is used and every key read is logged, so the test is
fully offline and deterministic.
"""
import numpy as np
import zarr
import xarray as xr


class CountingStore(dict):
    """A dict-backed zarr store that records every key read."""

    def __init__(self):
        super().__init__()
        self.reads = []

    def __getitem__(self, key):
        self.reads.append(key)
        return super().__getitem__(key)

    def get(self, key, default=None):
        self.reads.append(key)
        return super().get(key, default)

    def getitems(self, keys, **kwargs):
        keys = list(keys)
        self.reads.extend(keys)
        return {k: dict.__getitem__(self, k) for k in keys if dict.__contains__(self, k)}


def is_chunk_key(key):
    # chunk data keys look like "data/0.0"; metadata keys like "data/.zarray"
    return key.rsplit("/", 1)[-1][0].isdigit()


store = CountingStore()

shape = (200, 300)
chunks = (50, 100)
grp = zarr.open_group(store=store, mode="w")
arr = grp.create_dataset("data", shape=shape, chunks=chunks, dtype="f8")
arr[:] = np.arange(shape[0] * shape[1], dtype="f8").reshape(shape)
arr.attrs["_ARRAY_DIMENSIONS"] = ["y", "x"]
del arr

# open lazily, without dask chunks (as in the issue: ds is not chunked)
ds = xr.open_dataset(store, engine="zarr", chunks=None, consolidated=False)
print("dataset variables:", list(ds.variables))
print("variable.chunks before accessing ds.chunks:", ds["data"].variable.chunks)
print("chunks stored in encoding:", ds["data"].encoding["chunks"])

# only look at what accessing .chunks does
store.reads.clear()
chunks_result = ds.chunks
reads = sorted({k for k in store.reads if is_chunk_key(k)})

print("ds.chunks ->", dict(chunks_result))
print("chunk-data keys read while accessing ds.chunks:", reads)
print("number of chunk-data keys read:", len(reads),
      "(out of", (shape[0] // chunks[0]) * (shape[1] // chunks[1]), "chunks in the array)")

if reads:
    print(
        "BUG: accessing ds.chunks read all %d chunk(s) of data from the zarr store; "
        "the whole array was loaded into memory instead of only inspecting metadata"
        % len(reads)
    )
    print("BUG_REPRODUCED")
else:
    print("ds.chunks read no chunk data")
    print("BUG_NOT_REPRODUCED")
