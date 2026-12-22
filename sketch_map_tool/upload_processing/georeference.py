from io import BytesIO

import numpy as np
from numpy.typing import NDArray
from rasterio.io import MemoryFile
from rasterio.transform import from_bounds

from sketch_map_tool.models import Bbox


def georeference(img: NDArray, bbox: Bbox, bgr: bool = True) -> BytesIO:
    """Create a GeoTIFF from an image (map frame) and bounding box coordinates.

    The image (numpy array) should be in BGR (3 channels).
    If it is not in BGR the image is expected to contain detected markings and the
    result is expected to be vectorized.

    The Bounding Box is in WGS 84 / Pseudo-Mercator.
    """
    height, width = img.shape[:2]
    if bgr:
        data = img[:, :, ::-1].transpose(2, 0, 1)  # BGR to RGB, bands first
    else:
        data = img[np.newaxis, :, :]
    transform = from_bounds(
        bbox.lon_min,
        bbox.lat_min,
        bbox.lon_max,
        bbox.lat_max,
        width,
        height,
    )
    with MemoryFile() as memfile:
        with memfile.open(
            driver="GTiff",
            width=width,
            height=height,
            count=data.shape[0],
            dtype="uint8",
            crs="EPSG:3857",
            transform=transform,
        ) as dataset:
            dataset.write(data)
        return BytesIO(memfile.read())
