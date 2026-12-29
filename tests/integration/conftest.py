import json
from dataclasses import astuple
from io import BytesIO
from pathlib import Path
from types import MappingProxyType
from typing import Generator
from uuid import UUID

import geojson
import pytest
from celery.contrib.testing.tasks import ping  # noqa: F401
from flask import Flask
from flask.testing import FlaskClient
from flask_babel import Babel
from geojson.feature import FeatureCollection
from numpy.typing import NDArray
from testcontainers.postgres import PostgresContainer
from testcontainers.redis import RedisContainer

from sketch_map_tool import CELERY_CONFIG, get_locale
from sketch_map_tool import celery_app as smt_celery_app
from sketch_map_tool.celery_utils import get_async_result
from sketch_map_tool.config import CONFIG
from sketch_map_tool.database import client_flask as db_client_flask
from sketch_map_tool.helpers import merge, to_array, zip_
from sketch_map_tool.models import Bbox, PaperFormat, Size

# NOTE: Need to import app from routes module so that endpoints for flask test client
#   are registered correctly.
from sketch_map_tool.routes import app as smt_flask_app
from sketch_map_tool.upload_processing import clip
from sketch_map_tool.upload_processing.qr_code_reader import read_qr_code
from tests import FIXTURE_DIR
from tests import vcr_app as vcr
from tests.integration.utils import extract_uuid

INTEGRATION_DIR = Path(__file__).parent


def pytest_collection_modifyitems(items):
    for item in items:
        if INTEGRATION_DIR in item.path.parents:
            item.add_marker(pytest.mark.xdist_group("integration"))


#
# Session wide test setup of DB (redis and postgres) and workers (flask and celery)
#
@pytest.fixture(scope="session", autouse=True)
def postgres_container(monkeypatch_session):
    """Spin up a Postgres container available for all tests.

    Connection string will be different for each test session.
    """
    with PostgresContainer("postgres:15") as postgres:
        monkeypatch_session.setattr(
            CONFIG,
            "postgres_port",
            postgres.get_exposed_port(5432),
        )
        monkeypatch_session.setattr(CONFIG, "postgres_dbname", postgres.dbname)
        monkeypatch_session.setattr(CONFIG, "postgres_user", postgres.username)
        monkeypatch_session.setattr(CONFIG, "postgres_password", postgres.password)
        yield
    # cleanup


@pytest.fixture(scope="session", autouse=True)
def redis_container(monkeypatch_session):
    """Spin up a Redis container available for all tests.

    Connection string will be different for each test session.
    """
    with RedisContainer("redis:7") as redis:
        port = redis.get_exposed_port(6379)  # 6379 is default port of redis
        monkeypatch_session.setattr(CONFIG, "redis_port", port)
        yield redis
    # cleanup


@pytest.fixture(scope="session", autouse=True)
def celery_config(postgres_container, redis_container):
    """Set Celery config to point at testcontainers."""
    CELERY_CONFIG["result_backend"] = CONFIG.result_backend
    CELERY_CONFIG["broker_url"] = CONFIG.broker_url
    return CELERY_CONFIG


@pytest.fixture(scope="session", autouse=True)
def celery_app(celery_config, celery_session_app, postgres_container, redis_container):
    """Configure Celery test app."""
    celery_session_app.conf.update(celery_config)
    smt_celery_app.conf.update(celery_config)
    return celery_session_app


@pytest.fixture(scope="session")
def celery_worker_pool():
    return "solo"


@pytest.fixture(scope="session")
def celery_enable_logging():
    return True


@pytest.fixture(scope="session", autouse=True)
def celery_worker(
    celery_session_worker,
    postgres_container,
    redis_container,
    celery_worker_parameters,
):
    return celery_session_worker


@pytest.fixture(scope="session")
def flask_app() -> Generator[Flask, None, None]:
    smt_flask_app.config.update({"TESTING": True})
    Babel(smt_flask_app, locale_selector=get_locale)  # for translations
    yield smt_flask_app


@pytest.fixture(scope="session")
def flask_client(flask_app: Flask) -> FlaskClient:
    return flask_app.test_client()


#
# Test input
#
@pytest.fixture(scope="session")
def bbox() -> Bbox:
    return Bbox(
        lon_min=964472.1973848869,
        lat_min=6343459.035638228,
        lon_max=967434.6098457306,
        lat_max=6345977.635778541,
    )


@pytest.fixture(scope="session")
def size(layer: str) -> Size:
    if layer.startswith("oam"):
        return Size(width=1716, height=1436)
    else:
        return Size(width=1867, height=1587)


@pytest.fixture(scope="session")
def format_() -> PaperFormat:
    return PaperFormat(
        "A4",
        width=29.7,
        height=21,
        right_margin=5,
        map_margin=1.0,
        font_size=8,
        qr_scale=0.6,
        compass_scale=0.25,
        marker_scale=0.125,
        scale_height=1,
        scale_relative_xy=(-15, -30),
        scale_background_params=(-15, -30, 30, 60),
        scale_distance_to_text=20,
        qr_y=1.0,
        indent=0.25,
        qr_contents_distances_not_rotated=(2, 3),
        qr_contents_distance_rotated=3,
    )


@pytest.fixture(scope="session")
def orientation() -> str:
    return "landscape"


@pytest.fixture(scope="session")
def scale():
    return 10231.143861780083


@pytest.fixture(
    scope="session",
    params=["osm", "esri-world-imagery", "oam:59e62beb3d6412ef7220c58e"],
)
def layer(request):
    return request.param


@pytest.fixture(
    scope="session",
    params=(
        None,
        Path(FIXTURE_DIR / "logo-heigit-compact.svg"),
        # Path(FIXTURE_DIR / "logo-heigit-long.png"),
    ),
)
def logo(request) -> None | bytes:
    if request.param is None:
        return None
    return request.param.read_bytes()


@pytest.fixture
def uuid():
    return "654dd0d3-7bb0-4a05-8a68-517f0d9fc98e"


@pytest.fixture(scope="session")
def bbox_wgs84(layer):
    if layer.startswith("oam"):
        return Bbox(
            *[
                39.22999959389618,
                -6.841535317101005,
                39.25606520781678,
                -6.819872968487459,
            ]
        )
    else:
        return Bbox(lon_min=8.625, lat_min=49.3711, lon_max=8.7334, lat_max=49.4397)


# TODO: Fixture `sketch_map_marked` only works for landscape orientation.
@pytest.fixture(scope="session")
def params(layer, bbox, bbox_wgs84, size: Size, format_, orientation, logo):
    p = {
        "format": format_.title,
        "orientation": orientation,
        "bbox": json.dumps(astuple(bbox)),
        "bboxWGS84": json.dumps(astuple(bbox_wgs84)),
        "size": json.dumps(size.asdict()),
        "scale": "9051.161965312804",
        "layer": layer,
    }
    if logo is not None:
        p["logo"] = logo
    return p


@pytest.fixture(scope="session")
@vcr.use_cassette
def uuid_create(
    params,
    flask_client: FlaskClient,
    celery_app,
    tmp_path_factory,
) -> str:
    """UUID after request to /create and successful sketch map generation."""
    response = flask_client.post(
        "/create/results",
        data=params,
        follow_redirects=True,
    )
    assert response.status_code == 200

    uuid = extract_uuid(response.request.path)

    task = celery_app.AsyncResult(uuid)
    result = task.get(timeout=180)

    fn = tmp_path_factory.mktemp(uuid, numbered=False) / "sketch-map.pdf"
    with open(fn, "wb") as file:
        file.write(result.getbuffer())
    return uuid


@pytest.fixture(scope="session")
def sketch_map(uuid_create, tmp_path_factory) -> bytes:
    """Sketch Map as PDF."""
    path = tmp_path_factory.getbasetemp() / uuid_create / "sketch-map.pdf"
    with open(path, "rb") as file:
        return file.read()


@pytest.fixture(scope="session")
def map_frame(uuid_create, flask_app, tmp_path_factory) -> BytesIO:
    """Map Frame as PNG."""
    with flask_app.app_context():
        map_frame = db_client_flask.select_map_frame(UUID(uuid_create)).map_image
    path = tmp_path_factory.getbasetemp() / uuid_create / "map-frame.png"
    with open(path, "wb") as file:
        file.write(map_frame)
    return BytesIO(map_frame)


@pytest.fixture(scope="session")
def sketch_map_marked_path(layer, sketch_map) -> Path:
    """Photo of the sketch map with markings."""
    return FIXTURE_DIR / f"sketch-map-marked-{layer}.jpg"


@pytest.fixture(scope="session")
def sketch_map_marked(
    uuid_create, sketch_map_marked_path, monkeypatch_session
) -> bytes:
    """Photo of the sketch map with markings."""

    # NOTE: If you want to change the markings of this fixture:
    #   (1) Run tests. (2) Print PDF written to tmp dir by uuid_create fixture.
    #   (3) Put markings on printout. (4) Make a photo.
    #   (5) put photo file in fixture dir.
    # NOTE: The fixture of the photo of a sketch map with markings has always the same
    #   UUID. When reading QR code use UUID of current test run instead.

    def read_qr_code_(image):
        raw = dict(read_qr_code(image))
        raw["uuid"] = uuid_create
        return MappingProxyType(raw)

    monkeypatch_session.setattr(
        "sketch_map_tool.database.client_flask.read_qr_code",
        read_qr_code_,
    )

    with open(sketch_map_marked_path, "rb") as file:
        return file.read()


@pytest.fixture
def sketch_map_marked_osm() -> bytes:
    """Photo of the sketch map based on OSM with markings."""
    path = FIXTURE_DIR / "sketch-map-marked-osm.jpg"
    with open(path, "rb") as file:
        return file.read()


@pytest.fixture
def sketch_map_marked_esri() -> bytes:
    """Photo of the sketch map based on ESRI with markings."""
    path = FIXTURE_DIR / "sketch-map-marked-esri-world-imagery.jpg"
    with open(path, "rb") as file:
        return file.read()


@pytest.fixture(scope="session")
def map_frame_marked(
    flask_app,
    uuid_create,
    sketch_map_marked,
) -> NDArray:
    """Sketch map frame with markings as PNG."""
    with flask_app.app_context():
        map_frame = db_client_flask.select_map_frame(UUID(uuid_create)).map_image
    return clip(
        to_array(sketch_map_marked),
        to_array(map_frame),
    )


@pytest.fixture(scope="session")
@vcr.use_cassette
def uuid_digitize(
    uuid_create,
    sketch_map_marked,
    flask_client,
    celery_app,
    tmp_path_factory,
) -> str:
    """UUID after uploading files to /digitize and successful result generation."""

    data = {"file": [(BytesIO(sketch_map_marked), "sketch_map.png")], "consent": True}
    response = flask_client.post("/digitize/results", data=data, follow_redirects=True)

    uuid = extract_uuid(response.request.path)

    # Wait for tasks to be finished and retrieve results (vector and raster)
    vector = get_async_result(uuid, "vector-results").get(timeout=180)
    raster = get_async_result(uuid, "raster-results").get(timeout=180)

    # Write results to temporary test directory
    dir = tmp_path_factory.mktemp(uuid, numbered=False)
    path_raster = dir / "raster.zip"
    path_vector = dir / "vector.geojson"
    with open(path_vector, "w") as file:
        file.write(json.dumps(merge(vector)))
    with open(path_raster, "wb") as file:
        r = zip_(raster)
        file.write(r.getbuffer())
    return uuid


@pytest.fixture(scope="session")
def vector_path(uuid_digitize, tmp_path_factory) -> Path:
    return tmp_path_factory.getbasetemp() / uuid_digitize / "vector.geojson"


@pytest.fixture(scope="session")
def vector(vector_path) -> FeatureCollection:
    with open(vector_path, "r") as file:
        return geojson.load(file)


@pytest.fixture(scope="session")
def raster(uuid_digitize, tmp_path_factory) -> bytes:
    path = tmp_path_factory.getbasetemp() / uuid_digitize / "raster.zip"
    with open(path, "rb") as file:
        return file.read()


@pytest.fixture(scope="session")
def uuid_result_map(
    uuid_digitize,
    vector,
    flask_client,
    celery_app,
    tmp_path_factory,
) -> str:
    """UUID of the PDF result map."""
    response = flask_client.post(
        f"/digitize/pdf-map/{uuid_digitize}", follow_redirects=True
    )

    uuid = response.request.args.get("pdf-map")
    assert uuid is not None

    # Wait for tasks to be finished and retrieve result
    task = celery_app.AsyncResult(uuid)
    result: BytesIO = task.get(timeout=180)

    # Write result map to temporary test directory
    dir = tmp_path_factory.mktemp(uuid, numbered=False)
    path = dir / "result-map.pdf"
    with open(path, "wb") as file:
        file.write(result.getbuffer())
    return uuid


@pytest.fixture(scope="session")
def result_map(uuid_result_map, tmp_path_factory) -> bytes:
    """Result map as PDF."""
    path = tmp_path_factory.getbasetemp() / uuid_result_map / "result-map.pdf"
    with open(path, "rb") as file:
        return file.read()
