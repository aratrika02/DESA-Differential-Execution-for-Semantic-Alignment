from desa_obs import case, observe
import xarray as xr

def run():
    cond = xr.DataArray([1, 2, 3]) > 0
    with xr.set_options(keep_attrs=True):
        result = xr.where(cond, 1, 0)
    return {'values': result.values.tolist(), 'attrs': dict(result.attrs)}

case('global_true', lambda: run())
