from io import BytesIO
from pathlib import Path

import PIL
import pytest
from werkzeug.datastructures import FileStorage

from sketch_map_tool.exceptions import UploadLimitsExceededError, ValidationError
from sketch_map_tool.validators import (
    validate_bbox,
    validate_layer,
    validate_logo,
    validate_type,
    validate_uploaded_sketchmaps,
    validate_uuid,
)
from tests import FIXTURE_DIR

HEIGIT_LOGO_SVG_COMPACT = Path(FIXTURE_DIR / "logo-heigit-compact.svg").read_bytes()
HEIGIT_LOGO_SVG_LONG = Path(FIXTURE_DIR / "logo-heigit-long.svg").read_bytes()
HEIGIT_LOGO_PNG = Path(FIXTURE_DIR / "logo-heigit-long.png").read_bytes()
HEIGIT_LOGO_JPEG = Path(FIXTURE_DIR / "logo-heigit-compact.jpg").read_bytes()
HEIGIT_LOGO_WEBP = Path(FIXTURE_DIR / "logo-heigit-long.webp").read_bytes()


@pytest.mark.parametrize(
    "type_",
    ["sketch-map", "raster-results", "vector-results"],
)
def test_validate_type(type_):
    validate_type(type_)


@pytest.mark.parametrize("type_", ["", "foo", 3, None])
def test_validate_type_invalid(type_):
    with pytest.raises(ValueError):
        validate_type(type_)


def test_validate_uuid(uuid):
    validate_uuid(uuid)


def test_validate_uuid_invalid():
    with pytest.raises(ValueError):
        validate_uuid("")
    with pytest.raises(ValueError):
        validate_uuid("foo")


def test_validate_bbox(bbox_wgs84_str):
    validate_bbox(bbox_wgs84_str)


@pytest.mark.parametrize("bbox_str_", ["", "foo", "8.6,7.9,4.3", 3, None])
def test_validate_bbox_invalid(bbox_str_):
    with pytest.raises(ValueError):
        validate_bbox(bbox_str_)


def test_validate_uploaded_sketchmaps(file):
    before = PIL.Image.MAX_IMAGE_PIXELS
    try:
        PIL.Image.MAX_IMAGE_PIXELS = 1
        with pytest.raises(UploadLimitsExceededError):
            validate_uploaded_sketchmaps([file])
    finally:
        PIL.Image.MAX_IMAGE_PIXELS = before


def test_layer(layer):
    assert validate_layer(layer)


def test_layer_invalid():
    with pytest.raises(ValidationError):
        validate_layer("foo")


@pytest.mark.skip
def test_layer_invalid_():
    # TODO: Validate does not catch non-existing OAM item IDs
    with pytest.raises(ValidationError):
        validate_layer("oam:foo")


@pytest.mark.parametrize(
    "logo",
    [
        FileStorage(
            stream=BytesIO(HEIGIT_LOGO_PNG),
            filename="logo",
            content_type="image/png",
        ),
        FileStorage(
            stream=BytesIO(HEIGIT_LOGO_JPEG),
            filename="logo",
            content_type="image/jpeg",
        ),
        FileStorage(
            stream=BytesIO(HEIGIT_LOGO_SVG_COMPACT),
            filename="logo",
            content_type="image/svg+xml",
        ),
        FileStorage(
            stream=BytesIO(HEIGIT_LOGO_SVG_LONG),
            filename="logo",
            content_type="image/svg+xml",
        ),
        None,
    ],
)
def test_logo(logo):
    validate_logo([])


def test_logo_invalid():
    with pytest.raises(ValidationError):
        validate_logo(
            [
                FileStorage(
                    stream=BytesIO(HEIGIT_LOGO_WEBP),
                    filename="logo",
                    content_type="image/webp",
                )
            ]
        )
    with pytest.raises(ValidationError):
        validate_logo(
            [
                FileStorage(
                    stream=BytesIO(HEIGIT_LOGO_WEBP),
                    filename="logo",
                    content_type="image/png",
                )
            ]
        )
