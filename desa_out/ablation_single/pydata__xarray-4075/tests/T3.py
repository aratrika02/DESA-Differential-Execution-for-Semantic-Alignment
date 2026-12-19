from desa_obs import case, observe
import numpy as np
import xarray as xr

data = xr.DataArray(np.ones((2, 3)), dims=('x', 'y'))
weights = xr.DataArray([[True, True, False], [True, False, False]], dims=('x', 'y'))
case('mean_by_x', lambda: data.weighted(weights).mean(dim='y').values.tolist())
case('sum_of_weights_by_x', lambda: data.weighted(weights).sum_of_weights(dim='y').values.tolist())
case('remaining_dims', lambda: list(data.weighted(weights).mean(dim='y').dims))
