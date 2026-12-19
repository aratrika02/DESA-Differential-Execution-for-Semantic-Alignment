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

def run():
    store = CountingStore()
    grp = zarr.open_group(store=store, mode='w')
    arr = grp.create_dataset('data', shape=(6, 4), chunks=(2, 2), dtype='f8')
    arr[:] = np.arange(24, dtype='f8').reshape(6, 4)
    arr.attrs['_ARRAY_DIMENSIONS'] = ['x', 'y']
    with xr.open_dataset(store, engine='zarr', chunks=None, consolidated=False) as ds:
        mixed = ds.assign(other=xr.DataArray(np.arange(6), dims='x').chunk({'x': 3}))
        store.reads.clear()
        result = dict(mixed.chunks.items())
        observe('payload_count', len({k for k in store.reads if k.rsplit('/', 1)[-1][:1].isdigit()}))
        return result == {'x': (3, 3)}

case('mixed_chunks_match', lambda: run())
