from desa_obs import case, observe
import numpy as np
import zarr
import xarray as xr

class Store(dict):
    pass

def run():
    store = Store()
    grp = zarr.open_group(store=store, mode='w')
    arr = grp.create_dataset('data', shape=(4, 3), chunks=(2, 3), dtype='f8')
    arr[:] = np.arange(12, dtype='f8').reshape(4, 3)
    arr.attrs['_ARRAY_DIMENSIONS'] = ['y', 'x']
    with xr.open_dataset(store, engine='zarr', chunks=None, consolidated=False) as ds:
        var = ds['data'].variable
        observe('in_memory_before', bool(var._in_memory))
        observe('chunks_result', dict(ds.chunks.items()))
        observe('in_memory_after_chunks', bool(var._in_memory))
        observe('variable_chunksizes', dict(var.chunksizes))
        observe('values_sum', float(ds['data'].values.sum()))
    return True

case('run', lambda: run())
