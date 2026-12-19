from desa_obs import case, observe
import numpy as np
import xarray as xr

def inspect(prop, unify=False):
    data = np.arange(200).reshape(10, 20)
    ds = xr.Dataset({'a': (('x', 'y'), data), 'b': (('x', 'y'), data)})
    ds = ds.chunk({'x': 4, 'y': 5})
    ds['b'] = ds['b'].chunk({'y': 10})
    if unify:
        ds = ds.unify_chunks()
    return {dim: list(sizes) for dim, sizes in getattr(ds, prop).items()}

case('conflicting_chunks', lambda: inspect('chunks'))
case('conflicting_chunksizes', lambda: inspect('chunksizes'))
case('unified_chunks', lambda: inspect('chunks', unify=True))