from copy import deepcopy
from io import BytesIO

import geojson
import numpy as np
import rasterio
from geojson import FeatureCollection
from pyproj import Transformer
from rasterio.features import shapes
from rasterio.io import MemoryFile


def transform(feature: FeatureCollection) -> FeatureCollection:
    """Reproject GeoJSON from WebMercator to EPSG:4326"""
    transformer = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)
    raw = geojson.utils.map_tuples(
        lambda coordinates: transformer.transform(coordinates[0], coordinates[1]),
        deepcopy(feature),
    )
    return geojson.loads(geojson.dumps(raw))


def polygonize(geotiff: BytesIO, layer_name: str) -> geojson.FeatureCollection:
    with MemoryFile(geotiff.getbuffer()) as memfile:
        with memfile.open() as src:
            is_int = np.issubdtype(np.dtype(src.dtypes[0]), np.integer)

            # NOTE: for dtypes shapes() doesn't support (int64, uint32, float64, ...)
            # you'd have to read, range-check and cast; rasterio.band() can't do that.
            features = [
                geojson.Feature(
                    geometry=geom,
                    properties={"color": str(int(value) if is_int else value)},
                )
                for geom, value in shapes(
                    rasterio.band(src, 1),  # streams, no full read
                    mask=None,  # same as GDAL: nodata is polygonized too
                    transform=src.transform,
                    connectivity=4,
                )
            ]

    fc = geojson.FeatureCollection(features, name=layer_name)
    return transform(fc)
