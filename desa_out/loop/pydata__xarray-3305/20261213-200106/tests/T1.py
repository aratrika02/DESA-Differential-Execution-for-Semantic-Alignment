from desa_obs import case, observe
import xarray as xr

def quantile_attrs():
    da = xr.DataArray([0, 0], dims="x", attrs={"units": "K"})
    out = da.quantile(0.9, dim="x", keep_attrs=True)
    observe("input_attrs", dict(da.attrs))
    return dict(out.attrs)

case("result_attrs", lambda: quantile_attrs())
