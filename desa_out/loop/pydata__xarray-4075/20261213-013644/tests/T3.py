from desa_obs import case, observe
import numpy as np
import xarray as xr

dta = xr.Dataset({'a': ('x', [1.0, 1.0, 1.0])})
wgt = xr.DataArray(np.array([1, 1, 0], dtype=bool), dims='x')
case('a_mean', lambda: dta.weighted(wgt).mean()['a'].values.tolist())
case('a_sum_of_weights', lambda: dta.weighted(wgt).sum_of_weights()['a'].values.tolist())
