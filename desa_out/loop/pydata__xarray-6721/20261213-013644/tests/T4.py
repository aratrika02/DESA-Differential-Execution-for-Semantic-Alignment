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
    arr = grp.create_dataset('data', shape=(200, 300), chunks=(50, 100), dtype='f8')
    arr[:] = np.arange(60000, dtype='f8').reshape(200, 300)
    arr.attrs['_ARRAY_DIMENSIONS'] = ['y', 'x']
    expected = {'y': (100, 100), 'x': (200, 100)}
    with xr.open_dataset(store, engine='zarr', chunks={'y': 100, 'x': 200}, consolidated=False) as ds:
        store.reads.clear()
        case('dataset_chunks_match', lambda: dict(ds.chunks.items()) == expected)
        case('dataset_chunksizes_match', lambda: dict(ds.chunksizes.items()) == expected)
        case('array_chunksizes_match', lambda: dict(ds['data'].chunksizes.items()) == expected)
        observe('payload_count', len({k for k in store.reads if k.rsplit('/', 1)[-1][:1].isdigit()}))

case('chunked_zarr', lambda: run())
