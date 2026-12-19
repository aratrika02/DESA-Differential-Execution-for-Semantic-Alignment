from desa_obs import case, observe
import xarray as xr

def run():
    da = xr.DataArray(1)
    da.attrs['foo'] = 'bar'
    cond = da == 0
    result = xr.where(cond, -1, da)
    observe('default_value', result.item())
    observe('default_attrs', dict(result.attrs))
    if result.attrs != da.attrs:
        with xr.set_options(keep_attrs=True):
            result = xr.where(cond, -1, da)
    if result.attrs != da.attrs:
        try:
            result = xr.where(cond, -1, da, keep_attrs=True)
        except TypeError:
            pass
    return dict(result.attrs)

case('retained_attrs', lambda: run())
