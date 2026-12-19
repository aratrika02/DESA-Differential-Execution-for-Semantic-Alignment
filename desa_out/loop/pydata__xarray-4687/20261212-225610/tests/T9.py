from desa_obs import case, observe
import xarray as xr

def run():
    data = xr.DataArray([1, 2], dims='x', coords={'x': [10, 20]}, attrs={'units': 'm'})
    cond = data == 1
    result = xr.where(cond, data, 0)
    if result.attrs != data.attrs:
        with xr.set_options(keep_attrs=True):
            result = xr.where(cond, data, 0)
    if result.attrs != data.attrs:
        try:
            result = xr.where(cond, data, 0, keep_attrs=True)
        except TypeError:
            pass
    observe('selection', {'x': result['x'].values.tolist(), 'values': result.values.tolist()})
    return dict(result.attrs)

case('retained_attrs', lambda: run())
