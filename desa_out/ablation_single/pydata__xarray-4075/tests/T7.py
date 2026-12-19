from desa_obs import case, observe
import numpy as np
import xarray as xr

data = xr.DataArray([1.0, 1.0, 1.0])
weights = xr.DataArray([False, False, False])
case('mean_is_nan', lambda: bool(np.isnan(data.weighted(weights).mean().values.item())))
case('weight_total_is_nan', lambda: bool(np.isnan(data.weighted(weights).sum_of_weights().values.item())))
case('weighted_sum', lambda: data.weighted(weights).sum().values.item())
