from desa_obs import case, observe
import xarray as xr

def quantile_attrs(**kwargs):
    da = xr.DataArray([0, 0], dims="x", attrs={"units": "K"})
    with xr.set_options(keep_attrs=False):
        return dict(da.quantile(0.9, dim="x", **kwargs).attrs)

case("explicit_true_attrs", lambda: quantile_attrs(keep_attrs=True))
case("omitted_attrs", lambda: quantile_attrs())
