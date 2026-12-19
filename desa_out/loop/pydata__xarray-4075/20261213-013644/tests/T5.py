from desa_obs import case, observe
import numpy as np
import xarray as xr

dta = xr.DataArray([np.nan, 2.0, 4.0])
wgt = xr.DataArray(np.array([1, 1, 1], dtype=bool))
case('default_mean', lambda: dta.weighted(wgt).mean().values.tolist())
case('sum_of_weights', lambda: dta.weighted(wgt).sum_of_weights().values.tolist())
case('no_skip_mean_is_nan', lambda: bool(np.isnan(dta.weighted(wgt).mean(skipna=False).item())))
