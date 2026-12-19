from desa_obs import case, observe
import xarray as xr

def quantile_attrs(**kwargs):
    da = xr.DataArray([1, 2, 3, 4, 5, 6], [("x", [1, 1, 1, 2, 2, 2])], attrs={"units": "K"})
    with xr.set_options(keep_attrs="default"):
        out = da.groupby("x").quantile(0.5, **kwargs)
    if kwargs.get("keep_attrs"):
        observe("grouped_values", out.values.tolist())
    return dict(out.attrs)

case("grouped_attrs", lambda: quantile_attrs(keep_attrs=True))
case("grouped_default_attrs", lambda: quantile_attrs())
