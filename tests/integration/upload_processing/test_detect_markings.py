import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageOps

from sketch_map_tool import tasks
from sketch_map_tool.upload_processing import detect_markings


# NOTE: The models are loaded by the Celery worker (`init_worker_ml_models`),
#   which runs in a thread of this process (solo pool). Reuse them to save memory.
@pytest.fixture
def sam_predictor(celery_worker):
    return tasks.sam_predictor


@pytest.fixture
def yolo_osm_obj(celery_worker):
    return tasks.yolo_obj_osm


@pytest.fixture
def yolo_esri_obj(celery_worker):
    return tasks.yolo_obj_esri


@pytest.fixture
def yolo_cls(celery_worker):
    return tasks.yolo_cls


@pytest.mark.limit_memory("2.0 GB")
def test_detect_markings(
    layer,
    map_frame_marked,
    map_frame,
    yolo_osm_obj,
    yolo_esri_obj,
    yolo_cls,
    sam_predictor,
):
    """Test ML-pipeline with memory limit.

    If this test fails because the memory limit has been exceeded,
    than changes to ML-models lead to an increased memory Consumption.
    In this case resource availability in production need to be validated.
    """
    # NOTE: this is not an approval tests since the clipping is not deterministic
    if layer == "osm":
        yolo_obj = yolo_osm_obj
    else:
        yolo_obj = yolo_esri_obj
    markings = detect_markings(  # noqa
        map_frame_marked,
        np.asarray(Image.open(map_frame)),
        yolo_obj,
        yolo_cls,
        sam_predictor,
    )
    if layer.startswith("osm"):
        assert len(markings) in (7, 8)
    elif layer.startswith("esri"):
        assert len(markings) in (6, 7, 8, 9, 10)  # not deterministic
    elif layer.startswith("oam"):
        assert len(markings) == 7
    else:
        raise ValueError("Not reachable")

    # NOTE: uncomment for manual/visual assessment of detected markings
    # show_bbox_of_markings(map_frame_marked, markings)


def show_bbox_of_markings(map_frame_marked, markings):
    img = Image.fromarray(map_frame_marked)
    for m in markings:
        # draw bbox around each marking, derived from the mask m
        m[m == m.max()] = 255
        colored_marking = ImageOps.colorize(
            Image.fromarray(m).convert("L"), black="black", white="green"
        )
        img.paste(colored_marking, (0, 0), Image.fromarray(m))
        bbox = (
            np.min(np.where(m)[1]),
            np.min(np.where(m)[0]),
            np.max(np.where(m)[1]),
            np.max(np.where(m)[0]),
        )

        draw = ImageDraw.Draw(img)
        draw.rectangle(bbox, outline="red", width=2)
    img.show()
