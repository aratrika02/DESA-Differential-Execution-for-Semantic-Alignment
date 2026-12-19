from desa_obs import case, observe
import numpy as np
import xarray as xr

data = xr.DataArray([np.nan, 2.0, 4.0])
weights = xr.DataArray([True, True, True])
case('valid_weight_total', lambda: data.weighted(weights).sum_of_weights().values.item())
case('mean_skipping_nan', lambda: data.weighted(weights).mean(skipna=True).values.item())
case('mean_without_skipping_is_nan', lambda: bool(np.isnan(data.weighted(weights).mean(skipna=False).values.item())))
