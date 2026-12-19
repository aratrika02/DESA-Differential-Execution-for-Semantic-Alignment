from desa_obs import case, observe
import numpy as np
import zarr
import xarray as xr

def run():
    store = {}
    grp = zarr.open_group(store=store, mode='w')
    for name in ('a', 'b'):
        arr = grp.create_dataset(name, shape=(6,), chunks=(2,), dtype='f8')
        arr[:] = np.arange(6, dtype='f8')
        arr.attrs['_ARRAY_DIMENSIONS'] = ['x']
    with xr.open_dataset(store, engine='zarr', chunks=None, consolidated=False) as ds:
        uni = ds.unify_chunks()
        observe('unify_in_memory_before', [bool(uni[n].variable._in_memory) for n in ('a', 'b')])
        observe('unified_chunks', dict(uni.chunks.items()))
        observe('unify_in_memory_after', [bool(uni[n].variable._in_memory) for n in ('a', 'b')])
    return True

case('run', lambda: run())
