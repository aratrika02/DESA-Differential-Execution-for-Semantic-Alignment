from desa_obs import case, observe
import numpy as np
import xarray as xr

dta = xr.DataArray([1.0, 1.0, 1.0], attrs={'units': 'm'})
wgt = xr.DataArray(np.array([1, 1, 0], dtype=bool), attrs={'units': '1'})
case('mean_attrs', lambda: dict(dta.weighted(wgt).mean(keep_attrs=True).attrs))
