from typing import get_args
from uuid import UUID

import PIL.Image as Image
from PIL.Image import MAX_IMAGE_PIXELS, DecompressionBombError
from svglib.svglib import svg2rlg
from werkzeug.datastructures import FileStorage

from sketch_map_tool import CONFIG
from sketch_map_tool.definitions import REQUEST_TYPES
from sketch_map_tool.exceptions import UploadLimitsExceededError, ValidationError
from sketch_map_tool.helpers import N_
from sketch_map_tool.models import Bbox, LiteratureReference


def validate_type(type_: REQUEST_TYPES):
    """Validate result type values for API parameter `type_`"""
    if type_ not in list(get_args(REQUEST_TYPES)):
        raise ValidationError(
            N_(
                "{TYPE} is not a valid value for the request parameter 'type'. "
                "Allowed values are: {REQUEST_TYPES}"
            ),
            {"TYPE": type_, "REQUEST_TYPES": REQUEST_TYPES},
        )


def validate_uploaded_sketchmaps(files: list[FileStorage]):
    """Validation function for uploaded files."""

    max_nr_simultaneous_uploads = CONFIG.max_nr_simultaneous_uploads

    if len(files) > max_nr_simultaneous_uploads:
        raise UploadLimitsExceededError(
            N_(
                "You can only upload up to {MAX_NR_SIMULTANEOUS_UPLOADS} files at once."
            ),
            {"MAX_NR_SIMULTANEOUS_UPLOADS": max_nr_simultaneous_uploads},
        )

    # TODO: move verification to `insert_files()` for incremental validation
    for file in files:
        try:
            img = Image.open(file)
        except DecompressionBombError as error:
            raise UploadLimitsExceededError(
                N_(
                    "You can only upload pictures up to a total pixel count of "
                    "{max_image_pixels} pixels."
                ),
                {"max_image_pixels": MAX_IMAGE_PIXELS},
            ) from error
        del img
        file.seek(0)


def validate_uuid(uuid: str) -> UUID:
    """validation function for endpoint parameter <uuid>"""
    try:
        return UUID(uuid, version=4)
    except ValidationError as error:
        raise ValidationError(
            N_("The provided URL does not contain a valid UUID")
        ) from error


def validate_bbox(bbox: str):
    """validation function for endpoint parameter <bbox>"""
    try:
        if not isinstance(bbox, str):
            raise ValidationError
        _ = Bbox(*[float(coordinate) for coordinate in bbox.split(",")])
    except (ValidationError, TypeError) as error:
        raise ValidationError(
            N_("The provided URL does not contain a valid bounding box")
        ) from error


def validate_literature_reference(literature_reference: LiteratureReference):
    """Validate literature reference to not include empty strings."""
    if literature_reference.citation == "":
        raise ValidationError(
            N_(
                "Literature reference JSON fields should "
                "not contain empty strings as values."
            )
        )
    if literature_reference.img_src == "":
        raise ValidationError(
            N_(
                "Literature reference JSON fields should "
                "not contain empty strings as values."
            )
        )
    if literature_reference.url == "":
        raise ValidationError(
            N_(
                "Literature reference JSON fields should "
                "not contain empty strings as values."
            )
        )


def validate_layer(layer: str) -> str:
    lower_layer = layer.lower()
    if lower_layer.startswith(("osm", "esri")):
        return lower_layer.replace(":", "-").replace("_", "-")
    elif lower_layer.startswith("oam"):
        return lower_layer
    else:
        raise ValidationError(N_("Layer name should start with osm, esri or oam."))


def validate_logo(files: list[FileStorage]) -> str | bytes | None:
    if len(files) == 0:
        return None

    file = files[0]
    data = file.read()
    if not data:
        return None
    file.seek(0)

    try:
        match file.content_type:
            case "image/svg+xml":
                drawing = svg2rlg(file.stream)
                if drawing is None:
                    raise ValueError()
                file.seek(0)
                return file.read().decode("utf-8")
            case "image/png" | "image/jpeg":
                with Image.open(file.stream) as img:
                    img.verify()
                    if img.format not in ("PNG", "JPEG"):
                        raise TypeError()
                file.seek(0)
                return file.read()
            case _:
                raise TypeError()
    except Exception as error:
        raise ValidationError(
            N_(
                "Logo must be a PNG, JPEG or SVG. "
                "Content type must be image/png, image/jpeg or image/svg+xml"
            )
        ) from error
