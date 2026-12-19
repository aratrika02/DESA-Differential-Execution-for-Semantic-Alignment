from desa_obs import case, observe
import numpy as np
import xarray as xr

ds = xr.Dataset({
    'a': (('x', 'y'), [[1.0, 1.0, 1.0], [1.0, 1.0, 1.0]]),
    'b': (('x', 'y'), [[2.0, 2.0, 2.0], [4.0, 4.0, 4.0]]),
})
wgt = xr.DataArray(np.array([[1, 1, 0], [1, 0, 0]], dtype=bool), dims=('x', 'y'))

case('ds_sum_a', lambda: ds.weighted(wgt).sum(dim='y')['a'].values.tolist())
case('ds_sum_b', lambda: ds.weighted(wgt).sum(dim='y')['b'].values.tolist())
case('ds_mean_b', lambda: ds.weighted(wgt).mean(dim='y')['b'].values.tolist())
case('ds_sow_a', lambda: ds.weighted(wgt).sum_of_weights(dim='y')['a'].values.tolist())
