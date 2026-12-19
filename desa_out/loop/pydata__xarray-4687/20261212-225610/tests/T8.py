from desa_obs import case, observe
import xarray as xr

def run():
    cond = xr.DataArray([True, False], dims='x', coords={'x': [0, 1]})
    x = xr.DataArray([5, 6], dims='x', coords={'x': [0, 2]}, attrs={'units': 'm'})
    return xr.where(cond, x, 0).values.tolist()

case('misaligned', lambda: run())
