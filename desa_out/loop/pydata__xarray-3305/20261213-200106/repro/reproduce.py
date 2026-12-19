"""Reproduce: DataArray.quantile does not honor keep_attrs.

Issue MCVE:
    da = xr.DataArray([0, 0], dims="x", attrs={'units': 'K'})
    out = da.quantile(.9, dim='x', keep_attrs=True)
    out.attrs   # -> OrderedDict()  (expected: {'units': 'K'})
"""
import xarray as xr

da = xr.DataArray([0, 0], dims="x", attrs={"units": "K"})
out = da.quantile(0.9, dim="x", keep_attrs=True)
print("da.attrs before:", dict(da.attrs))
print("out.attrs after da.quantile(0.9, dim='x', keep_attrs=True):", dict(out.attrs))

# Same problem for the Dataset path that DataArray.quantile delegates to.
ds = xr.Dataset({"a": ("x", [0, 0], {"units": "K"})})
ds_out = ds.quantile(0.9, dim="x", keep_attrs=True)
print("ds.quantile(..., keep_attrs=True) dataset attrs:", dict(ds_out.attrs))
print("ds.quantile(..., keep_attrs=True) variable attrs:", dict(ds_out["a"].attrs))

if dict(out.attrs) != {"units": "K"}:
    print("BUG_REPRODUCED")
else:
    print("BUG_NOT_REPRODUCED")
