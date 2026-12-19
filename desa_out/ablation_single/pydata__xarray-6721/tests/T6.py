from desa_obs import case, observe
import numpy as np
import zarr
import xarray as xr

class CountingStore(dict):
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

def inspect():
    store = CountingStore()
    group = zarr.open_group(store=store, mode='w')
    arr = group.create_dataset('data', shape=(6,), chunks=(2,), dtype='f8')
    arr[:] = np.arange(6, dtype='f8')
    arr.attrs['_ARRAY_DIMENSIONS'] = ['x']
    with xr.open_dataset(store, engine='zarr', chunks=None, consolidated=False) as ds:
        a = ds['data']
        store.reads.clear()
        try:
            chunks = a.chunks
            return None if chunks is None else [list(axis) for axis in chunks]
        finally:
            observe('payload_keys_read', len({k for k in store.reads if k.rsplit('/', 1)[-1][:1].isdigit()}))

case('array_chunks', lambda: inspect())