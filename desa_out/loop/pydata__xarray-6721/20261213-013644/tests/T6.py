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
    with xr.open_dataset(store, engine='zarr', chunks=None, consolidated=False) as ds:
        array = ds['data']
        store.reads.clear()
        result = array.chunks
        observe('payload_count', len({k for k in store.reads if k.rsplit('/', 1)[-1][:1].isdigit()}))
        observe('storage_chunks', list(array.encoding['chunks']))
        return result

case('array_chunks', lambda: run())
