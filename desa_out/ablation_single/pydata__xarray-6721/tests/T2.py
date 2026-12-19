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
    arr = group.create_dataset('data', shape=(5, 7), chunks=(3, 4), dtype='f8')
    arr[:] = np.arange(35, dtype='f8').reshape(5, 7)
    arr.attrs['_ARRAY_DIMENSIONS'] = ['y', 'x']
    with xr.open_dataset(store, engine='zarr', chunks=None, cache=False, consolidated=False) as ds:
        store.reads.clear()
        try:
            return dict(ds.chunksizes)
        finally:
            observe('payload_keys_read', len({k for k in store.reads if k.rsplit('/', 1)[-1][:1].isdigit()}))

case('dataset_chunksizes', lambda: inspect())