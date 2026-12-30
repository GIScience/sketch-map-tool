import logging
from io import BytesIO
from typing import TYPE_CHECKING

from celery import Task
from celery.signals import setup_logging, worker_process_init, worker_process_shutdown
from geojson import FeatureCollection
from numpy.typing import NDArray

from sketch_map_tool import CONFIG, map_generation
from sketch_map_tool import celery_app as celery
from sketch_map_tool.database import client_celery as db_client_celery
from sketch_map_tool.definitions import get_attribution
from sketch_map_tool.exceptions import MarkingDetectionError
from sketch_map_tool.helpers import N_, merge, to_array
from sketch_map_tool.models import Bbox, Legend, MapFrame, PaperFormat, Size
from sketch_map_tool.openaerialmap import client as oam_client
from sketch_map_tool.upload_processing import (
    clip,
    georeference,
    polygonize,
    post_process,
)
from sketch_map_tool.upload_processing.detect_markings import detect_markings
from sketch_map_tool.upload_processing.ml_models import (
    init_model,
    select_computation_device,
)
from sketch_map_tool.wms import client as wms_client

if TYPE_CHECKING:
    from sam2.sam2_image_predictor import SAM2ImagePredictor
    from ultralytics import YOLO
    from ultralytics_MB import YOLO as YOLO_MB

# Initialized once per worker process by `init_worker_ml_models`
sam_predictor: SAM2ImagePredictor
yolo_obj_osm: YOLO_MB
yolo_obj_esri: YOLO_MB
yolo_cls: YOLO


@worker_process_init.connect
def init_worker_db_connection(**_) -> None:
    """Initializing database connection for worker."""
    logging.debug("Initialize database connection.")
    db_client_celery.open_connection()
    db_client_celery.migrate_schema()


@worker_process_init.connect
def init_worker_ml_models(**_) -> None:
    """Initializing machine-learning models for worker.

    Custom trained model for object detection (obj) and classification (cls) of
    markings and colors.

    Zero shot segment anything model (sam) for automatic mask generation.
    """
    import torch
    from sam2.build_sam import build_sam2
    from sam2.sam2_image_predictor import SAM2ImagePredictor
    from ultralytics import YOLO
    from ultralytics_MB import YOLO as YOLO_MB

    logging.info("Initialize ml-models.")

    global sam_predictor
    global yolo_obj_osm
    global yolo_obj_esri
    global yolo_cls

    device = select_computation_device()
    sam2_model = build_sam2(
        config_file=CONFIG.model_type_sam,
        ckpt_path=None,
        device=device,
    )
    sam2_model.load_state_dict(
        torch.load(init_model(CONFIG.sam_checkpoint), map_location=device)
    )
    sam_predictor = SAM2ImagePredictor(sam2_model)

    yolo_obj_osm = YOLO_MB(init_model(CONFIG.yolo_osm_obj))
    yolo_obj_esri = YOLO_MB(init_model(CONFIG.yolo_esri_obj))
    yolo_cls = YOLO(init_model(CONFIG.yolo_cls))


@worker_process_shutdown.connect
def shutdown_worker(**_) -> None:
    """Closing database connection for worker"""
    logging.debug("Closing database connection.")
    db_client_celery.close_connection()


@setup_logging.connect
def on_setup_logging(**_) -> None:
    level = getattr(logging, CONFIG.log_level.upper())
    format = "%(asctime)s - %(levelname)s - %(filename)s - %(funcName)s - %(message)s"
    logging.basicConfig(
        level=level,
        format=format,
    )


# 1. GENERATE SKETCH MAP & QUALITY REPORT
#
@celery.task(bind=True)
def generate_sketch_map(
    self: Task,
    bbox: Bbox,
    bbox_wgs84: Bbox,
    format_: PaperFormat,
    orientation: str,
    size: Size,
    scale: float,
    layer: str,
    logo: bytes | None = None,
) -> BytesIO:
    """Generate and returns a sketch map as PDF and stores the map frame in DB."""
    if layer.startswith("oam"):
        map_image = oam_client.get_map_image(bbox_wgs84, size, layer)
    else:
        map_image = wms_client.get_map_image(bbox, size, layer)

    map_image_buffer = BytesIO()
    map_image.save(map_image_buffer, format="PNG")
    map_image_buffer.seek(0)

    qr_code_ = map_generation.create_qr_code(
        self.request.id,
        bbox,
        layer,
        format_,
    )
    map_pdf, map_img = map_generation.generate_pdf(
        map_image,
        qr_code_,
        format_,
        scale,
        layer,
        logo,
    )
    db_client_celery.insert_map_frame(
        map_img,
        map_image_buffer,
        self.request.id,
        bbox,
        bbox_wgs84,
        format_,
        orientation,
        layer,
        scale,
    )
    return map_pdf


# 2. DIGITIZE RESULTS
#
@celery.task
def georeference_sketch_map(
    file_id: int,
    file_name: str,
    map_frame: NDArray,
    layer: str,
    bbox: Bbox,
) -> tuple[str, str, BytesIO]:
    """Clip and georeference a given sketch map."""
    sketch_map_uploaded = db_client_celery.select_file(file_id)
    sketch_map_frame = clip(to_array(sketch_map_uploaded), map_frame)
    return (
        file_name,
        get_attribution(layer),
        georeference(sketch_map_frame, bbox),
    )


@celery.task
def digitize_markings(
    georeference_results: tuple[str, str, BytesIO],
    file_id: int,
    file_name: str,
    map_frame: NDArray,
    layer: str,
    bbox: Bbox,
) -> FeatureCollection:
    """Detect and vectorize markings on given georeferenced sketch map."""
    sketch_map_frame = to_array(georeference_results[-1].getvalue())

    if layer == "osm":
        yolo_obj = yolo_obj_osm
    elif layer.startswith(("esri-world-imagery", "oam")):
        yolo_obj = yolo_obj_esri
    else:
        raise ValueError("Unexpected layer: " + layer)

    markings: list[NDArray] = detect_markings(
        sketch_map_frame,
        map_frame,
        yolo_obj,
        yolo_cls,
        sam_predictor,
    )
    # m = marking
    l = []  # noqa: E741
    for m in markings:
        m: BytesIO = georeference(m, bbox, bgr=False)
        m: FeatureCollection = polygonize(
            m,
            layer_name=file_name,
        )
        m: FeatureCollection = post_process(m, file_name, bbox)
        l.append(m)
    if len(l) == 0:
        raise MarkingDetectionError(
            N_(f"For '{file_name}' (ID: {file_id}) no markings have been detected.")
        )
    return merge(l)


# 3. RESULT MAP (PDF)
#
#
@celery.task
def generate_result_map(
    map_frame: MapFrame,
    markings: FeatureCollection,
    legend: Legend | None,
) -> BytesIO:
    return map_generation.generate_result_map_pdf(map_frame, markings, legend)


@celery.task(ignore_result=True)
def cleanup_map_frames() -> None:
    """Cleanup map frames stored in the database."""
    db_client_celery.cleanup_map_frames()


@celery.task(ignore_result=True)
def cleanup_blobs(file_ids: list[int]) -> None:
    """Cleanup uploaded files stored in the database."""
    db_client_celery.cleanup_blob(file_ids)


@celery.task(ignore_result=True)
def cleanup_old_blobs() -> None:
    """Cleanup old uploaded files without consent stored in the database."""
    db_client_celery.cleanup_old_blobs()
