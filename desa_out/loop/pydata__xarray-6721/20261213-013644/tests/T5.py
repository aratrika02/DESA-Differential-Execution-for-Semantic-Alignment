from desa_obs import case, observe
import numpy as np
import xarray as xr

def make_dataset():
    ds = xr.Dataset({'a': ('x', np.arange(6)), 'b': ('x', np.arange(6))})
    return ds.assign(a=ds['a'].chunk({'x': 2}), b=ds['b'].chunk({'x': 4}))

case('inconsistent_chunks', lambda: dict(make_dataset().chunks.items()))
case('unified_chunks_match', lambda: dict(make_dataset().unify_chunks().chunks.items()) == {'x': (2, 2, 2)})
