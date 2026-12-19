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

def payload_count(store):
    return len({k for k in store.reads if k.rsplit('/', 1)[-1][:1].isdigit()})

def run():
    store = CountingStore()
    grp = zarr.open_group(store=store, mode='w')
    arr = grp.create_dataset('data', shape=(200, 300), chunks=(50, 100), dtype='f8')
    arr[:] = np.arange(60000, dtype='f8').reshape(200, 300)
    arr.attrs['_ARRAY_DIMENSIONS'] = ['y', 'x']
    store.reads.clear()
    with xr.open_dataset(store, engine='zarr', chunks=None, consolidated=False) as ds:
        observe('open_payload_count', payload_count(store))
        store.reads.clear()
        result = dict(ds.chunks.items())
        observe('chunks_payload_count', payload_count(store))
        return result

case('dataset_chunks', lambda: run())
