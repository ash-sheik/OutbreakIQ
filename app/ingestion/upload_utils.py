
import os

from dotenv import load_dotenv
from fastapi import HTTPException, UploadFile


load_dotenv()

DEFAULT_MAX_UPLOAD_SIZE_MB = 10


def get_max_upload_size_bytes() -> int:
    """Return the configured maximum upload size in bytes."""

    raw_value = os.getenv(
        "OUTBREAKIQ_MAX_UPLOAD_SIZE_MB",
        str(DEFAULT_MAX_UPLOAD_SIZE_MB),
    )

    try:
        size_mb = int(raw_value)
    except (TypeError, ValueError) as error:
        raise RuntimeError(
            "OUTBREAKIQ_MAX_UPLOAD_SIZE_MB must be a positive integer."
        ) from error

    if size_mb < 1:
        raise RuntimeError(
            "OUTBREAKIQ_MAX_UPLOAD_SIZE_MB must be at least 1."
        )

    return size_mb * 1024 * 1024


async def read_csv_upload(file: UploadFile) -> bytes:
    """
    Validate and read a CSV upload within the configured size limit.

    The uploaded file is always closed before returning or raising.
    """

    try:
        if not file.filename or not file.filename.lower().endswith(".csv"):
            raise HTTPException(
                status_code=400,
                detail="Only CSV files are allowed",
            )

        max_size = get_max_upload_size_bytes()

        content = await file.read(max_size + 1)

        if len(content) > max_size:
            raise HTTPException(
                status_code=413,
                detail=(
                    "Uploaded file exceeds the maximum allowed size "
                    f"of {max_size // (1024 * 1024)} MB."
                ),
            )

        return content

    finally:
        await file.close()
