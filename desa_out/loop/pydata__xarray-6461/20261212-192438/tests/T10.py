from desa_obs import case, observe
import xarray as xr

cond = xr.Dataset({'a': ('x', [True, False])}, attrs={'attr': 'cond'})
x = xr.Dataset({'a': ('x', [1, 1])}, attrs={'attr': 'x'})

def run():
    result = xr.where(cond, x, 0, keep_attrs=True)
    return {'is_dataset': isinstance(result, xr.Dataset), 'values': result['a'].values.tolist(), 'attrs': dict(result.attrs)}

case('dataset_x', lambda: run())
