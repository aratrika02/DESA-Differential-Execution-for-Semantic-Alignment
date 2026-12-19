from desa_obs import case, observe
import numpy as np
import zarr
import xarray as xr
from xarray.core.common import get_chunksizes

def run():
    store = {}
    grp = zarr.open_group(store=store, mode='w')
    for name in ('a', 'b'):
        arr = grp.create_dataset(name, shape=(6,), chunks=(2,), dtype='f8')
        arr[:] = np.arange(6, dtype='f8')
        arr.attrs['_ARRAY_DIMENSIONS'] = ['x']
    with xr.open_dataset(store, engine='zarr', chunks=None, consolidated=False) as ds:
        sub = ds.isel(x=slice(0, 4))
        vs = [sub['a'].variable, sub['b'].variable]
        observe('in_memory_before', [bool(v._in_memory) for v in vs])
        observe('sizes_result', dict(get_chunksizes(vs).items()))
        observe('in_memory_after', [bool(v._in_memory) for v in vs])
    return True

case('run', lambda: run())
