from desa_obs import case, observe
import numpy as np
import xarray as xr

dta = xr.DataArray([1.0, 1.0, 1.0])
wgt = xr.DataArray(np.array([1, 1, 0], dtype=bool))
case('mean', lambda: dta.weighted(wgt).mean().values.tolist())
