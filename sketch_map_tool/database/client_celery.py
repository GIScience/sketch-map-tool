import logging
from io import BytesIO
from uuid import UUID

import psycopg
from psycopg import Connection
from psycopg.errors import UndefinedTable

from sketch_map_tool import __version__
from sketch_map_tool.config import CONFIG
from sketch_map_tool.exceptions import (
    CustomFileDoesNotExistAnymoreError,
    CustomFileNotFoundError,
)
from sketch_map_tool.helpers import N_
from sketch_map_tool.models import Bbox, PaperFormat

db_conn: Connection | None = None


def open_connection() -> None:
    global db_conn
    db_conn = psycopg.connect(CONFIG.postgres_url, autocommit=True)


def close_connection() -> None:
    global db_conn
    if isinstance(db_conn, Connection) and not db_conn.closed:
        db_conn.close()


def get_connection() -> Connection:
    """Return the connection opened during initialization of the Celery worker."""
    if db_conn is None:
        raise RuntimeError("Database connection has not been opened.")
    return db_conn


def migrate_schema() -> None:
    query = """
        ALTER TABLE map_frame ADD COLUMN IF NOT EXISTS scale FLOAT;
        ALTER TABLE map_frame ADD COLUMN IF NOT EXISTS file_without_markers BYTEA;
    """
    with get_connection().cursor() as curs:
        curs.execute(query)


def insert_map_frame(
    file: BytesIO,
    file_without_markers: BytesIO,
    uuid: UUID,
    bbox: Bbox,
    bbox_wgs84: Bbox,
    format_: PaperFormat,
    orientation: str,
    layer: str,
    scale: float,
) -> None:
    """Insert map frame alongside map generation parameters into the database.

    The UUID is the primary key.
    The map frame is needed for georeferencing the uploaded files (sketch maps).
    """
    create_query = """
        CREATE TABLE IF NOT EXISTS map_frame(
            uuid UUID PRIMARY KEY,
            file BYTEA,
            file_without_markers BYTEA,
            bbox VARCHAR,
            bbox_wgs84 VARCHAR,
            centroid VARCHAR,
            centroid_wgs84 VARCHAR,
            format VARCHAR,
            orientation VARCHAR,
            layer VARCHAR,
            scale FLOAT,
            version VARCHAR,
            created TIMESTAMP WITH TIME ZONE DEFAULT now(),
            downloaded TIMESTAMP WITH TIME ZONE,
            iso_a2 VARCHAR DEFAULT NULL
            )
    """
    insert_query = """
        INSERT INTO map_frame (
            uuid,
            file,
            file_without_markers,
            bbox,
            bbox_wgs84,
            centroid,
            centroid_wgs84,
            format,
            orientation,
            layer,
            version,
            scale
            )
        VALUES (
            %s,
            %s,
            %s,
            %s,
            %s,
            %s,
            %s,
            %s,
            %s,
            %s,
            %s,
            %s)
    """
    with get_connection().cursor() as curs:
        curs.execute(create_query)
        curs.execute(
            insert_query,
            (
                str(uuid),
                file.read(),
                file_without_markers.read(),
                bbox.wkt,
                bbox_wgs84.wkt,
                bbox.centroid.wkt,
                bbox_wgs84.centroid.wkt,
                str(format_),
                orientation,
                layer,
                __version__,
                scale,
            ),
        )


def cleanup_map_frames() -> None:
    """Cleanup map frames which are old and without consent.

    Only set file and bbox to null. Keep metadata.
    This function is called by a periodic celery task.
    """
    query = """
    UPDATE
        map_frame
    SET
        file = NULL,
        file_without_markers = NULL,
        bbox = NULL,
        bbox_wgs84 = NULL
    WHERE
        created < NOW() - %s::INTERVAL
        AND NOT EXISTS (
            SELECT
                *
            FROM
                blob
            WHERE
                map_frame.uuid = blob.map_frame_uuid
                AND consent = TRUE);
    """
    with get_connection().cursor() as curs:
        try:
            curs.execute(query, [CONFIG.cleanup_map_frames_interval])
        except UndefinedTable:
            logging.info("Table `map_frame` does not exist yet. Nothing todo.")


def cleanup_blob(file_ids: list[int] | tuple[int, ...]) -> None:
    """Cleanup uploaded files (sketch maps) without consent.

    Only set file and name to null. Keep metadata.
    This function is called after digitization.
    """
    query = """
    UPDATE
        blob
    SET
        file = NULL,
        file_name = NULL
    WHERE
        id = %s
        AND consent = FALSE;
    """
    with get_connection().cursor() as curs:
        try:
            curs.executemany(query, [[i] for i in file_ids])
        except UndefinedTable:
            logging.info("Table `blob` does not exist yet. Nothing todo.")


def cleanup_old_blobs() -> None:
    """Cleanup uploaded files (sketch maps) without consent.

    Only set file and name to null. Keep metadata.
    This function is called periodically via Celery beat.
    """
    query = """
    UPDATE
        blob
    SET
        file = NULL,
        file_name = NULL
    WHERE
        file IS NOT NULL
        AND consent = FALSE
        AND ts < NOW() - INTERVAL '1 day';  -- matches result_expires setting
    """
    with get_connection().cursor() as curs:
        try:
            curs.execute(query)
        except UndefinedTable:
            logging.info("Table `blob` does not exist yet. Nothing todo.")


def select_file(id_: int) -> bytes:
    """Get an uploaded file stored in the database by ID."""
    query = "SELECT file FROM blob WHERE id = %s"
    with get_connection().cursor() as curs:
        curs.execute(query, [id_])
        raw = curs.fetchone()
        if raw:
            if raw[0] is None:
                raise CustomFileDoesNotExistAnymoreError(
                    N_("The file with the id: {ID} does not exist anymore"), {"ID": id_}
                )
            return raw[0]
        else:
            raise CustomFileNotFoundError(
                N_("There is no file in the database with the id: {ID}"), {"ID": id_}
            )


def delete_file(id_: int) -> None:
    query = "DELETE FROM blob WHERE id = %s"
    with get_connection().cursor() as curs:
        curs.execute(query, [id_])
