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
    aux = group.create_dataset('aux', shape=(6,), chunks=(2,), dtype='f8')
    aux[:] = np.arange(10, 16, dtype='f8')
    aux.attrs['_ARRAY_DIMENSIONS'] = ['x']
    with xr.open_dataset(store, engine='zarr', chunks=None, consolidated=False) as opened:
        ds = opened.set_coords('aux')
        ds['data'] = xr.DataArray(np.arange(6), dims='x').chunk({'x': 4})
        a = ds['data']
        store.reads.clear()
        try:
            return {dim: list(sizes) for dim, sizes in a.chunksizes.items()}
        finally:
            observe('coordinate_payload_keys_read', len({k for k in store.reads if k.startswith('aux/') and k.rsplit('/', 1)[-1][:1].isdigit()}))

case('array_chunksizes', lambda: inspect())