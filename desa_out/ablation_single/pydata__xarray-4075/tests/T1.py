from desa_obs import case, observe
import numpy as np
import xarray as xr

dta = xr.DataArray([1.0, 1.0, 1.0])
wgt = xr.DataArray(np.array([1, 1, 0], dtype=bool))
case('mean', lambda: dta.weighted(wgt).mean().values.item())
case('sum_of_weights', lambda: dta.weighted(wgt).sum_of_weights().values.item())
case('weighted_sum', lambda: dta.weighted(wgt).sum().values.item())
