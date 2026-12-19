from desa_obs import case, observe
import xarray as xr

def quantile_attrs(global_choice, **kwargs):
    da = xr.DataArray([0, 0], dims="x", attrs={"units": "K"})
    with xr.set_options(keep_attrs=global_choice):
        return dict(da.quantile(0.9, dim="x", **kwargs).attrs)

case("default_attrs", lambda: quantile_attrs("default"))
case("explicit_false_attrs", lambda: quantile_attrs(True, keep_attrs=False))
