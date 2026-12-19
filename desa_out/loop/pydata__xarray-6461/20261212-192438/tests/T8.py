from desa_obs import case, observe
import xarray as xr

cond = xr.DataArray([True, False], dims='x', attrs={'attr': 'cond'})

def run(**kwargs):
    result = xr.where(cond, 1, 0, **kwargs)
    return {'values': result.values.tolist(), 'attrs': dict(result.attrs)}

case('default_mode', lambda: run())
with xr.set_options(keep_attrs=True):
    case('explicit_false', lambda: run(keep_attrs=False))
