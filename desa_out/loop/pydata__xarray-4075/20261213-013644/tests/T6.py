from desa_obs import case, observe
import numpy as np
import xarray as xr

dta = xr.DataArray([1.0, 1.0, 1.0])
wgt = xr.DataArray(np.array([0, 0, 0], dtype=bool))
case('mean_is_nan', lambda: bool(np.isnan(dta.weighted(wgt).mean().item())))
case('sum_of_weights_is_nan', lambda: bool(np.isnan(dta.weighted(wgt).sum_of_weights().item())))
case('weighted_sum', lambda: dta.weighted(wgt).sum().values.tolist())
