from desa_obs import case, observe
import numpy as np
import xarray as xr

def inspect(prop):
    ds = xr.Dataset({'a': ('x', np.arange(6)), 'b': ('y', np.arange(4))})
    return dict(getattr(ds, prop))

case('chunks', lambda: inspect('chunks'))
case('chunksizes', lambda: inspect('chunksizes'))