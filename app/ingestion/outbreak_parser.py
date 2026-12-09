
from pydantic import ValidationError

from app.models.outbreak import Outbreak


def parse_outbreak(record: dict) -> Outbreak:
    """Convert an outbreak dictionary into a validated Outbreak object."""
    return Outbreak.model_validate(record)


def parse_multiple_outbreaks(records: list[dict]) -> list[Outbreak]:
    """Validate multiple outbreak records and return valid objects."""
    validated_outbreaks = []

    for record in records:
        outbreak = parse_outbreak(record)
        validated_outbreaks.append(outbreak)

    return validated_outbreaks


def parse_outbreaks_with_errors(records: list[dict]):
    """Validate records and separate valid records from invalid records."""
    valid_outbreaks = []
    invalid_records = []

    for index, record in enumerate(records):
        # csv.DictReader stores extra values under a None key.
        if None in record:
            invalid_records.append({
                "record_index": index,
                "unique_id": record.get("unique_id"),
                "original_record": record.copy(),
                "errors": [
                    {
                        "type": "extra_csv_values",
                        "loc": [None],
                        "msg": (
                            "CSV row contains more values than "
                            "the header defines"
                        ),
                        "input": record[None],
                    }
                ],
            })
            continue

        try:
            outbreak = parse_outbreak(record)
            valid_outbreaks.append(outbreak)

        except ValidationError as error:
            invalid_records.append({
                "record_index": index,
                "unique_id": record.get("unique_id"),
                "original_record": record.copy(),
                "errors": error.errors(include_context=False),
            })

    return valid_outbreaks, invalid_records
