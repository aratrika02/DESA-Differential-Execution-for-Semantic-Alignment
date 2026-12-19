from desa_obs import case, observe
import numpy as np
import xarray as xr

dta = xr.DataArray([[1.0, 1.0, 1.0], [1.0, 1.0, 1.0]], dims=('x', 'y'))
wgt = xr.DataArray(np.array([[1, 1, 0], [1, 0, 0]], dtype=bool), dims=('x', 'y'))

def means():
    result = dta.weighted(wgt).mean(dim='y')
    observe('remaining_dims', list(result.dims))
    return result.values.tolist()

case('means', lambda: means())
case('sums_of_weights', lambda: dta.weighted(wgt).sum_of_weights(dim='y').values.tolist())
