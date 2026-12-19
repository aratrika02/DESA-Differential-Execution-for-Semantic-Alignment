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
    for name in ('data', 'aux'):
        arr = grp.create_dataset(name, shape=(6,), chunks=(2,), dtype='f8')
        arr[:] = np.arange(1, 7, dtype='f8')
        arr.attrs['_ARRAY_DIMENSIONS'] = ['x']
    grp['data'].attrs['coordinates'] = 'aux'
    with xr.open_dataset(store, engine='zarr', chunks=None, consolidated=False) as ds:
        array = ds['data']
        observe('has_aux_coord', 'aux' in array.coords)
        store.reads.clear()
        result = dict(array.chunksizes.items())
        observe('payload_keys', sorted({k for k in store.reads if k.rsplit('/', 1)[-1][:1].isdigit()}))
        return result

case('array_chunksizes', lambda: run())
