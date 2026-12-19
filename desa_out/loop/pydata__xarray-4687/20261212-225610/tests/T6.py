from desa_obs import case, observe
import numpy as np
import xarray as xr

def added(keep):
    a = xr.DataArray([0, 1], dims='x', coords={'x': [0, 1]}, attrs={'attr': 'first'})
    a['x'].attrs['attr'] = 'first_coord'
    b = xr.DataArray([1, 2], dims='x', attrs={'attr': 'second'})
    return xr.apply_ufunc(np.add, a, b, keep_attrs=keep)

def kept():
    result = added(True)
    return {'array': dict(result.attrs), 'coord': dict(result['x'].attrs)}

case('kept_metadata', lambda: kept())
case('dropped_attrs', lambda: dict(added(False).attrs))
