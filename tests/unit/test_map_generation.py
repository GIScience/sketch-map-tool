import json
import os
from io import BytesIO
from pathlib import Path

import numpy as np
import pymupdf
import pytest
from geojson import FeatureCollection
from PIL import Image
from pytest_approval.main import verify_image
from reportlab.graphics.shapes import Drawing
from reportlab.pdfgen import canvas

from sketch_map_tool.definitions import A0, A1, A2, A3, A4, LETTER, TABLOID
from sketch_map_tool.map_generation import create_qr_code as generate_qr_code
from sketch_map_tool.map_generation.generate_pdf import (
    generate_pdf,
    generate_result_map_pdf,
    get_aruco_markers,
    get_compass,
    pdf_page_to_img,
)
from sketch_map_tool.models import (
    AtlasPosition,
    Legend,
    LegendEntry,
    MapFrame,
    PaperFormat,
)
from tests import FIXTURE_DIR
from tests import vcr_app as vcr

HEIGIT_LOGO_SVG_COMPACT = Path(FIXTURE_DIR / "logo-heigit-compact.svg").read_text()
HEIGIT_LOGO_SVG_LONG = Path(FIXTURE_DIR / "logo-heigit-long.svg").read_text()
HEIGIT_LOGO_PNG_LONG = Path(FIXTURE_DIR / "logo-heigit-long.png").read_bytes()
HEIGIT_LOGO_JEPG_COMPACT = Path(FIXTURE_DIR / "logo-heigit-compact.jpg").read_bytes()


@pytest.fixture
def pdf():
    buffer = BytesIO()
    canv = canvas.Canvas(buffer)
    canv.drawString(100, 100, "Quality Report")
    canv.save()
    buffer.seek(0)
    return buffer


@pytest.fixture
def map_image_path(request) -> Path:
    """Map image from WMS."""
    orientation = request.getfixturevalue("orientation")
    return FIXTURE_DIR / "map-img-{}.jpg".format(orientation)


@pytest.fixture
def map_image(request):
    """Map image from WMS."""
    orientation = request.getfixturevalue("orientation")
    p = FIXTURE_DIR / "map-img-{}.jpg".format(orientation)
    return Image.open(p)


@pytest.fixture
def qr_code(uuid, bbox, format_, layer):
    return generate_qr_code(uuid, bbox, layer, format_)


@pytest.fixture
def qr_code_approval(uuid, bbox, monkeypatch):
    """QR code with fewer parameters for approval tests."""
    monkeypatch.setattr(
        "sketch_map_tool.map_generation.qr_code.__version__",
        "2026.7.2",
    )
    return generate_qr_code(uuid, bbox, "osm", A4)


@pytest.fixture
def legend_entries() -> list[LegendEntry]:
    path = FIXTURE_DIR / "legend_entries.json"
    with open(path, "r") as file:
        entries = json.load(file)
    return [LegendEntry(**entry) for entry in entries]


# NOTE: Parametrized tests are split over multiple tests to keep numbers down
@pytest.mark.parametrize("orientation", ["portrait"])
@pytest.mark.parametrize(
    "logo",
    [
        None,
        HEIGIT_LOGO_SVG_LONG,
        HEIGIT_LOGO_JEPG_COMPACT,
    ],
)
@vcr.use_cassette
def test_generate_pdf_logo(uuid, bbox, map_image, orientation, logo) -> None:
    layer = "osm"
    format_ = A4
    qr_code = generate_qr_code(uuid, bbox, layer, format_)
    sketch_map, sketch_map_template = generate_pdf(
        map_image, qr_code, format_, 1283.129, layer, logo
    )
    assert isinstance(sketch_map, BytesIO)
    assert isinstance(sketch_map_template, BytesIO)


# NOTE: Parametrized tests are split over multiple tests to keep numbers down
@pytest.mark.parametrize("paper_format", [A0, A1, A2, A3, A4, LETTER, TABLOID])
@pytest.mark.parametrize("orientation", ["landscape", "portrait"])
@vcr.use_cassette
def test_generate_pdf_paper_format_orientation(
    uuid,
    bbox,
    map_image,
    paper_format: PaperFormat,
    orientation: str,
) -> None:
    layer = "osm"
    qr_code = generate_qr_code(uuid, bbox, layer, paper_format)
    sketch_map, sketch_map_template = generate_pdf(
        map_image,
        qr_code,
        paper_format,
        1283.129,
        layer,
        HEIGIT_LOGO_SVG_COMPACT,
    )
    assert isinstance(sketch_map, BytesIO)
    assert isinstance(sketch_map_template, BytesIO)


# NOTE: To reduce number of approvals, parameter numbers are kept low.
@pytest.mark.parametrize("orientation", ["landscape"])
@pytest.mark.parametrize("paper_format", [A4])
@pytest.mark.parametrize(
    "logo",
    [
        HEIGIT_LOGO_SVG_COMPACT,
        HEIGIT_LOGO_PNG_LONG,
    ],
)
@pytest.mark.skipif(os.getenv("CI") is not None, reason="Detected CI environment")
def test_generate_pdf_sketch_map_approval(
    map_image,
    qr_code_approval,
    paper_format,
    orientation,
    logo,
) -> None:
    sketch_map, sketch_map_template = generate_pdf(
        map_image, qr_code_approval, paper_format, 1283.129, "osm", logo
    )
    # NOTE: The resulting PDFs across multiple test runs have slight non-visual
    # differences leading to a failure when using `verify_binary` on the PDFs.
    # That is why here they are converted to images for comparison first.
    with pymupdf.open(stream=sketch_map, filetype="pdf") as doc:
        # NOTE: For high resolution needed to read images such as aruco markers
        # matrix would have to be defined and given to get_pixmap.
        # This would result in larger file sizes.
        image = doc.load_page(0).get_pixmap().tobytes(output="png")
    assert verify_image(image, extension=".png")
    assert verify_image(
        sketch_map_template.read(),
        extension=".png",
    )


@pytest.mark.parametrize("orientation", ["landscape", "portrait"])
@pytest.mark.parametrize("paper_format", [A1, A4])
@pytest.mark.skipif(os.getenv("CI") is not None, reason="Detected CI environment")
def test_generate_pdf_sketch_map_numbered_approval(
    map_image,
    qr_code_approval,
    paper_format,
    orientation,
) -> None:
    sketch_map, sketch_map_template = generate_pdf(
        map_image,
        qr_code_approval,
        paper_format,
        1283.129,
        "osm",
        HEIGIT_LOGO_SVG_COMPACT,
        AtlasPosition(row=1, column=9, n_rows=10, n_columns=10),
    )
    with pymupdf.open(stream=sketch_map, filetype="pdf") as doc:
        image = doc.load_page(0).get_pixmap().tobytes(output="png")
    assert verify_image(image, extension=".png")


@pytest.mark.parametrize("orientation", ["landscape"])
@pytest.mark.parametrize("paper_format", ["a1", "a4"])
@pytest.mark.skipif(os.getenv("CI") is not None, reason="Detected CI environment")
def test_generate_pdf_result_map_approval(
    uuid,
    map_image_path: Path,
    bbox,
    bbox_wgs84,
    paper_format,
    orientation,
    legend_entries: list[LegendEntry],
) -> None:
    markings = FeatureCollection(
        features=[
            {
                "type": "Feature",
                "properties": {"marker-color": "#0E6EB8"},
                "geometry": {"type": "Point", "coordinates": [8.677307, 49.410000]},
            },
            {
                "type": "Feature",
                "properties": {"marker-color": "#B03060"},
                "geometry": {"type": "Point", "coordinates": [8.667993, 49.404847]},
            },
            {
                "type": "Feature",
                "properties": {"fill": "#2E8B57", "fill-opacity": 0.5},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [8.671985, 49.407056],
                            [8.682629, 49.407056],
                            [8.682629, 49.412944],
                            [8.671985, 49.412944],
                            [8.671985, 49.407056],
                        ],
                        [
                            [8.675976, 49.409264],
                            [8.675976, 49.410736],
                            [8.678638, 49.410736],
                            [8.678638, 49.409264],
                            [8.675976, 49.409264],
                        ],
                    ],
                },
            },
        ],
    )
    map_frame = MapFrame(
        uuid=uuid,
        map_image=map_image_path.read_bytes(),
        bbox_4326=bbox_wgs84,
        bbox_3857=bbox,
        format=paper_format,
        orientation=orientation,
        layer="osm",
    )

    sketch_map = generate_result_map_pdf(
        map_frame,
        markings,
        Legend(title="", entries=legend_entries),
    )

    # NOTE: The resulting PDFs across multiple test runs have slight non-visual
    # differences leading to a failure when using `verify_binary` on the PDFs.
    # That is why here they are converted to images for comparison first.
    with pymupdf.open(stream=sketch_map, filetype="pdf") as doc:
        # NOTE: For high resolution needed to read images such as aruco markers
        # matrix would have to be defined and given to get_pixmap.
        # This would result in larger file sizes.
        image = doc.load_page(0).get_pixmap().tobytes(output="png")
    assert verify_image(image, extension=".png")


def test_get_compass(format_):
    compass = get_compass(format_.compass_scale)
    assert isinstance(compass, Drawing)


def test_pdf_page_to_img(pdf):
    img_buffer = pdf_page_to_img(pdf, img_format="png")
    try:
        img = Image.open(img_buffer)  # noqa: F841
        # img.show()  # For manual visual test
        assert True
    except:  # noqa
        assert False


def test_get_aruco_makers():
    markers = get_aruco_markers(size=100)
    assert len(markers) == 8
    for m in markers:
        assert isinstance(m, np.ndarray)
        buffer = BytesIO()
        Image.fromarray(m).save(buffer, format="PNG")
        assert verify_image(buffer.getvalue(), extension=".png", content_only=True)
