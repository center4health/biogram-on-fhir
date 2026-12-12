"""DynamoDB + S3 utilities for patient data storage.

DynamoDB stores metadata and S3 paths. S3 stores the actual FHIR data.
"""

import asyncio
import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime
from itertools import islice
from typing import Any

import aioboto3

logger = logging.getLogger(__name__)


class DynamoDBError(Exception):
    """Raised when a DynamoDB operation fails."""


class S3Error(Exception):
    """Raised when an S3 operation fails."""


class SQSError(Exception):
    """Raised when an SQS operation fails."""


def chunk_list(items: list[Any], chunk_size: int) -> Iterator[list[Any]]:
    """Split a list into chunks of specified size."""
    iterator = iter(items)
    while chunk := list(islice(iterator, chunk_size)):
        yield chunk


def get_s3_key(patient_id: str, record_type: str = "fhir") -> str:
    """Generate S3 key for patient data."""
    return f"{record_type}/{patient_id}.json"


# =============================================================================
# S3 Operations
# =============================================================================


async def get_fhir_from_s3(
    bucket: str,
    s3_paths: list[str],
    region: str = "us-west-2",
) -> dict[str, dict[str, Any] | None]:
    """
    Fetch FHIR data from S3 for multiple paths.

    Args:
        bucket: S3 bucket name.
        s3_paths: List of S3 keys to fetch.
        region: AWS region.

    Returns:
        Dict mapping s3_path to FHIR data (or None if not found).
    """
    session = aioboto3.Session()
    async with session.client("s3", region_name=region) as s3_client:
        results: dict[str, dict[str, Any] | None] = {}

        async def fetch_one(s3_path: str) -> tuple[str, dict[str, Any] | None]:
            try:
                response = await s3_client.get_object(Bucket=bucket, Key=s3_path)
                body = await response["Body"].read()
                return s3_path, json.loads(body.decode("utf-8"))
            except s3_client.exceptions.NoSuchKey:
                return s3_path, None

        tasks = [fetch_one(path) for path in s3_paths]
        fetched = await asyncio.gather(*tasks, return_exceptions=True)

        for result in fetched:
            if isinstance(result, Exception):
                logger.warning("Failed to fetch from S3: %s", result)
            else:
                path, data = result
                results[path] = data

        return results


async def write_fhir_to_s3(
    bucket: str,
    patient_fhir: dict[str, dict[str, Any]],
    region: str = "us-west-2",
) -> dict[str, str]:
    """
    Write FHIR data to S3 for multiple patients.

    Args:
        bucket: S3 bucket name.
        patient_fhir: Dict mapping patient_id to FHIR data.
        region: AWS region.

    Returns:
        Dict mapping patient_id to S3 path where data was written.
    """
    session = aioboto3.Session()
    async with session.client("s3", region_name=region) as s3_client:
        s3_paths: dict[str, str] = {}

        async def write_one(
            patient_id: str, fhir_data: dict[str, Any]
        ) -> tuple[str, str]:
            s3_key = get_s3_key(patient_id)
            await s3_client.put_object(
                Bucket=bucket,
                Key=s3_key,
                Body=json.dumps(fhir_data).encode("utf-8"),
                ContentType="application/json",
            )
            return patient_id, s3_key

        tasks = [
            write_one(pid, fhir) for pid, fhir in patient_fhir.items()
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        for result in results:
            if isinstance(result, Exception):
                logger.warning("Failed to write to S3: %s", result)
            else:
                pid, s3_key = result
                s3_paths[pid] = s3_key

        return s3_paths


# =============================================================================
# DynamoDB Operations
# =============================================================================


async def get_patients_from_dynamo(
    table_name: str,
    patient_ids: list[str],
    region: str = "us-west-2",
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """
    Batch retrieve patient metadata from DynamoDB.

    Args:
        table_name: Name of the DynamoDB table.
        patient_ids: List of FHIR patient IDs to retrieve.
        region: AWS region.

    Returns:
        Tuple of (found_patients_dict, missing_patient_ids_list):
        - found_patients_dict: Mapping of patient_id to metadata (includes
          s3_path, time_last_specimen, time_last_update, version).
        - missing_patient_ids_list: Patient IDs not found in DynamoDB.
    """
    session = aioboto3.Session()
    async with session.resource("dynamodb", region_name=region) as dynamodb:
        found_patients: dict[str, dict[str, Any]] = {}
        all_patient_ids = set(patient_ids)

        for batch in chunk_list(patient_ids, 100):
            request_items = {
                table_name: {"Keys": [{"patient_id": pid} for pid in batch]}
            }

            response = await dynamodb.batch_get_item(RequestItems=request_items)

            if table_name in response.get("Responses", {}):
                for item in response["Responses"][table_name]:
                    patient_id = item["patient_id"]
                    found_patients[patient_id] = item

            # Handle unprocessed keys (throttling)
            unprocessed = response.get("UnprocessedKeys", {})
            while unprocessed:
                response = await dynamodb.batch_get_item(RequestItems=unprocessed)
                if table_name in response.get("Responses", {}):
                    for item in response["Responses"][table_name]:
                        patient_id = item["patient_id"]
                        found_patients[patient_id] = item
                unprocessed = response.get("UnprocessedKeys", {})

        found_ids = set(found_patients.keys())
        missing_ids = list(all_patient_ids - found_ids)

        logger.debug(
            "get_patients_from_dynamo: found=%d, missing=%d",
            len(found_patients),
            len(missing_ids),
        )
        return found_patients, missing_ids


async def write_patient_to_dynamo(
    table: Any,
    patient_id: str,
    s3_path: str,
    time_last_specimen: str | None = None,
) -> dict[str, Any]:
    """
    Update a patient record in DynamoDB (last-write-wins).

    Args:
        table: DynamoDB Table resource.
        patient_id: FHIR patient ID (primary key).
        s3_path: S3 path where FHIR data is stored.
        time_last_specimen: Optional new specimen timestamp.

    Returns:
        Dict with 'success' and 'updated_attributes'.
    """
    current_time = datetime.now(UTC).isoformat()

    update_parts = [
        "fhir_s3_path = :fhir_s3_path",
        "time_last_update = :time_last_update",
        "version = if_not_exists(version, :zero) + :inc",
    ]
    expression_values: dict[str, Any] = {
        ":fhir_s3_path": s3_path,
        ":time_last_update": current_time,
        ":zero": 0,
        ":inc": 1,
    }

    if time_last_specimen:
        update_parts.append("time_last_specimen = :specimen_time")
        expression_values[":specimen_time"] = time_last_specimen

    response = await table.update_item(
        Key={"patient_id": patient_id},
        UpdateExpression="SET " + ", ".join(update_parts),
        ExpressionAttributeValues=expression_values,
        ReturnValues="ALL_NEW",
    )

    logger.debug("write_patient_to_dynamo: patient_id=%s", patient_id)
    return {"success": True, "updated_attributes": response.get("Attributes", {})}


async def write_patients_to_dynamo(
    table_name: str,
    patient_metadata: dict[str, dict[str, Any]],
    region: str = "us-west-2",
) -> dict[str, Any]:
    """
    Update multiple patient records in DynamoDB concurrently (last-write-wins).

    Args:
        table_name: Name of the DynamoDB table.
        patient_metadata: Dict mapping patient_id to metadata with keys:
            - s3_path: str (required) - S3 path where FHIR data is stored.
            - time_last_specimen: str | None - Optional specimen timestamp.
        region: AWS region.

    Returns:
        Dict with 'successful' (list), 'failed' (list), 'success_count',
        'failure_count', and 'total'.
    """
    session = aioboto3.Session()
    async with session.resource("dynamodb", region_name=region) as dynamodb:
        table = await dynamodb.Table(table_name)

        tasks = [
            write_patient_to_dynamo(
                table=table,
                patient_id=patient_id,
                s3_path=data["fhir_s3_path"],
                time_last_specimen=data.get("time_last_specimen"),
            )
            for patient_id, data in patient_metadata.items()
        ]

        results = await asyncio.gather(*tasks, return_exceptions=True)

        successful = [r for r in results if r.get("success")]
        failed = [r for r in results if not r.get("success")]

        logger.info(
            "write_patients_to_dynamo: success=%d, failed=%d",
            len(successful),
            len(failed),
        )

        return {
            "successful": successful,
            "failed": failed,
            "total": len(results),
            "success_count": len(successful),
            "failure_count": len(failed),
        }


# =============================================================================
# SQS Operations
# =============================================================================


async def send_s3_paths_to_sqs(
    queue_url: str,
    bucket: str,
    s3_paths: dict[str, str],
    region: str = "us-west-2",
) -> dict[str, Any]:
    """
    Send S3 paths of new/modified patients to an SQS queue.

    Each message body is JSON with patient_id, bucket, and key so the
    receiver can directly call s3.get_object without parsing.

    Args:
        queue_url: SQS queue URL.
        bucket: S3 bucket name.
        s3_paths: Dict mapping patient_id to S3 key.
        region: AWS region.

    Returns:
        Dict with 'success_count' and 'failure_count'.
    """
    if not s3_paths:
        return {"success_count": 0, "failure_count": 0}

    session = aioboto3.Session()
    async with session.client("sqs", region_name=region) as sqs_client:
        success_count = 0
        failure_count = 0

        # SQS SendMessageBatch supports up to 10 messages per call.
        # The Id field is required by the API as a batch-local correlation key
        # so we can match Successful/Failed responses back to each message.
        for batch in chunk_list(list(s3_paths.items()), 10):
            entries = [
                {
                    "Id": str(i),
                    "MessageBody": json.dumps({
                        "patient_id": pid,
                        "bucket": bucket,
                        "key": s3_key,
                    }),
                }
                for i, (pid, s3_key) in enumerate(batch)
            ]

            try:
                response = await sqs_client.send_message_batch(
                    QueueUrl=queue_url,
                    Entries=entries,
                )
                success_count += len(response.get("Successful", []))
                failed = response.get("Failed", [])
                failure_count += len(failed)
                for f in failed:
                    logger.warning(
                        "SQS send failed for %s: %s",
                        f.get("Id"),
                        f.get("Message"),
                    )
            except Exception as e:
                logger.error("SQS batch send failed: %s", e)
                failure_count += len(entries)

        logger.info(
            "send_s3_paths_to_sqs: sent=%d, failed=%d",
            success_count,
            failure_count,
        )
        return {"success_count": success_count, "failure_count": failure_count}
