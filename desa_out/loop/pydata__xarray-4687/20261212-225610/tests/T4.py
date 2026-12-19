from desa_obs import case, observe
import xarray as xr

def run(keep):
    cond = xr.DataArray([True, False], dims='x', attrs={'source': 'mask'})
    with xr.set_options(keep_attrs=keep):
        return dict(xr.where(cond, 1, 0).attrs)

case('keep', lambda: run(True))
case('drop', lambda: run(False))
