from desa_obs import case, observe
import numpy as np
import xarray as xr

data = xr.DataArray([1.0, 2.0])

def construct(weights):
    data.weighted(weights)

case('list_weights', lambda: construct([1, 2]))
case('missing_weights', lambda: construct(xr.DataArray([np.nan, 2.0])))
