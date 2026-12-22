from io import BytesIO

from sketch_map_tool.upload_processing import georeference


def test_georeference_map_frame(map_frame, bbox):
    buffer = georeference(map_frame, bbox)
    assert isinstance(buffer, BytesIO)

    # Too manually check the image uncomment following code.
    # import cv2
    # import numpy as np

    # buffer.seek(0)
    # img = cv2.imdecode(
    #     np.frombuffer(buffer.read(), dtype="uint8"), cv2.IMREAD_UNCHANGED
    # )
    # cv2.imshow("image", img)
    # cv2.waitKey(0)
    # cv2.destroyAllWindows()


def test_georeference_markings_detected(sketch_map_frame_markings_detected, bbox):
    buffer = georeference(sketch_map_frame_markings_detected, bbox)
    assert isinstance(buffer, BytesIO)

    # Too manually check the image uncomment following code.
    # import cv2
    # import numpy as np

    # buffer.seek(0)
    # img = cv2.imdecode(
    #     np.frombuffer(buffer.read(), dtype="uint8"), cv2.IMREAD_UNCHANGED
    # )
    # cv2.imshow("image", img)
    # cv2.waitKey(0)
    # cv2.destroyAllWindows()
