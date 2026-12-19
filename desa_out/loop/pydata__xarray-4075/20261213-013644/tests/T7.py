from desa_obs import case, observe
import numpy as np
import xarray as xr

dta = xr.DataArray([1.0, 3.0, 99.0])
integers = xr.DataArray(np.array([1, 3, 0], dtype=int))
fractions = xr.DataArray(np.array([0.5, 1.5, 0.0], dtype=float))
case('integer_mean', lambda: dta.weighted(integers).mean().values.tolist())
case('integer_sum_of_weights', lambda: dta.weighted(integers).sum_of_weights().values.tolist())
case('fractional_mean', lambda: dta.weighted(fractions).mean().values.tolist())
case('fractional_sum_of_weights', lambda: dta.weighted(fractions).sum_of_weights().values.tolist())
