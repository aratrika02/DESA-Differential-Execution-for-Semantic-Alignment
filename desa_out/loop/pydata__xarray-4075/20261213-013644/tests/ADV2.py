from desa_obs import case, observe
import numpy as np
import xarray as xr

data = xr.DataArray(np.array([[1, 2, 3], [4, 5, 6]]), dims=('x', 'y'))
wgt = xr.DataArray(np.array([[1, 1, 0], [1, 0, 0]], dtype=bool), dims=('x', 'y'))

case('mean_all', lambda: round(float(data.weighted(wgt).mean(dim=('x', 'y')).values), 6))
case('sow_all', lambda: data.weighted(wgt).sum_of_weights(dim=('x', 'y')).values.tolist())
case('sum_all', lambda: data.weighted(wgt).sum(dim=('x', 'y')).values.tolist())

d1 = xr.DataArray(np.array([1, 2, 3]), dims='y')
case('mean_bcast', lambda: d1.weighted(wgt).mean(dim='y').values.tolist())
case('sow_bcast', lambda: d1.weighted(wgt).sum_of_weights(dim='y').values.tolist())

def err(f):
    try:
        f()
    except Exception as e:
        return type(e).__name__
    return 'no error'

case('nonda_error', lambda: err(lambda: d1.weighted([True, False, True])))
case('nan_weights_error', lambda: err(lambda: d1.weighted(xr.DataArray([1.0, np.nan, 1.0], dims='y'))))
