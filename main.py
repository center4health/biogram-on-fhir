"""FHIR patient data synchronization with DynamoDB caching.

This script fetches patient microbiology observations from a FHIR server
and caches them in DynamoDB for efficient retrieval. It supports incremental
updates by tracking the last specimen time for each patient.
"""

import asyncio
import logging
import os
import sys
from dataclasses import dataclass
from typing import Any

import aiohttp
from dotenv import load_dotenv

from utils.db import (
    get_fhir_from_s3,
    get_patients_from_dynamo,
    send_s3_paths_to_sqs,
    write_fhir_to_s3,
    write_patients_to_dynamo,
)
from utils.fhir import FHIRAuthError, FHIRQueryError, get_oauth_token, query

logger = logging.getLogger(__name__)


@dataclass
class Config:
    """Application configuration from environment variables."""

    auth_endpoint: str
    fhir_endpoint: str
    client_id: str
    fhir_key: str
    patient_list_ids: list[str]
    dynamodb_table: str
    s3_bucket: str
    sqs_queue_url: str
    aws_region: str

    @classmethod
    def from_env(cls) -> "Config":
        """Load configuration from environment variables.

        Raises:
            ValueError: If required environment variables are missing.
        """
        load_dotenv()

        required_vars = {
            "AUTH_ENDPOINT": os.getenv("AUTH_ENDPOINT"),
            "FHIR_ENDPOINT": os.getenv("FHIR_ENDPOINT"),
            "CLIENT_ID": os.getenv("CLIENT_ID"),
            "FHIR_KEY": os.getenv("FHIR_KEY"),
            "PATIENT_LIST_IDS": os.getenv("PATIENT_LIST_IDS"),
            "S3_BUCKET": os.getenv("S3_BUCKET"),
            "SQS_QUEUE_URL": os.getenv("SQS_QUEUE_URL"),
        }

        missing = [name for name, value in required_vars.items() if not value]
        if missing:
            raise ValueError(
                f"Missing required environment variables: {', '.join(missing)}"
            )

        return cls(
            auth_endpoint=required_vars["AUTH_ENDPOINT"],
            fhir_endpoint=required_vars["FHIR_ENDPOINT"],
            client_id=required_vars["CLIENT_ID"],
            fhir_key=required_vars["FHIR_KEY"],
            patient_list_ids=required_vars["PATIENT_LIST_IDS"].split(","),
            s3_bucket=required_vars["S3_BUCKET"],
            sqs_queue_url=required_vars["SQS_QUEUE_URL"],
            dynamodb_table=os.getenv("DYNAMODB_TABLE", "fhir"),
            aws_region=os.getenv("AWS_REGION", "us-west-2"),
        )


@dataclass
class SyncResult:
    """Result of a patient data synchronization run."""

    total: int
    found_in_cache: int
    fetched_from_fhir: int


def _extract_patient_ids(patient_list: dict[str, Any]) -> list[str]:
    """Extract patient IDs from a FHIR List resource."""
    patient_ids = []
    entries = patient_list.get("entry", [])

    if not entries:
        return patient_ids

    list_resource = entries[0].get("resource", {})
    for entry in list_resource.get("entry", []):
        reference = entry.get("item", {}).get("reference", "")
        if "/" in reference:
            patient_id = reference.split("/")[1]
            patient_ids.append(patient_id)

    return patient_ids


def _build_observation_url(
    fhir_endpoint: str, patient_id: str, since_date: str | None = None
) -> str:
    """Build FHIR Observation query URL with includes."""
    base_url = (
        f"{fhir_endpoint}/Observation"
        f"?patient={patient_id}"
        f"&category=micro"
        f"&_include=Observation:hasMember:Observation"
        f"&_include=Observation:specimen:Specimen"
    )
    if since_date:
        base_url += f"&date=gt{since_date}"
    return base_url


def _build_encounter_url(
    fhir_endpoint: str, patient_id: str, since_date: str | None = None
) -> str:
    """Build FHIR Encounter query."""
    base_url = (
        f"{fhir_endpoint}/Encounter"
        f"?patient={patient_id}"
    )
    if since_date:
        base_url += f"&date=gt{since_date}"
    return base_url


def _build_patient_url(
    fhir_endpoint: str, patient_id: str
) -> str:
    """Build FHIR Patient query."""
    base_url = (
        f"{fhir_endpoint}/Patient"
        f"?identifier={patient_id}"
    )
    return base_url

def _parse_resource_id(reference: str) -> str | None:
    """Extract resource ID from a FHIR reference string
    (e.g., 'Observation/123' -> '123')."""
    return reference.split("/")[1] if "/" in reference else None


def _extract_member_refs(resource: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Extract hasMember references from a FHIR resource."""
    return [
        (member["reference"], member)
        for member in resource.get("hasMember", [])
        if member.get("reference")
    ]


def _process_matched_observation(
    resource: dict[str, Any],
    specimen_map: dict[str, dict[str, Any]],
    isolate_map: dict[str, dict[str, Any]],
) -> None:
    """Build specimen and isolate maps from a matched observation."""
    for isolate in resource.get("hasMember", []):
        ref = isolate.get("reference", "")
        resource_id = _parse_resource_id(ref)
        if resource_id:
            isolate_map[resource_id] = isolate

    specimen = resource.get("specimen")
    if specimen:
        ref = specimen.get("reference", "")
        resource_id = _parse_resource_id(ref)
        if resource_id:
            specimen_map[resource_id] = specimen


def _process_bundles(
    patients: list[str],
    microbiology: list[dict[str, Any]],
) -> tuple[
        list[tuple[str, dict[str, Any]]],
        dict[str, str | None], dict[str, dict[str, Any]]
    ]:
    """
    Process FHIR microbiology bundles to extract observations and build reference maps.

    Returns:
        Tuple of (member_refs, specimen_times, fhir_data) where specimen_times maps
        patient_id to the latest specimen time, and fhir_data contains only patients
        with valid data.
    """
    fhir_data: dict[str, dict[str, Any]] = {}
    specimen_map: dict[str, dict[str, Any]] = {}
    isolate_map: dict[str, dict[str, Any]] = {}
    member_refs: list[tuple[str, dict[str, Any]]] = []
    specimen_times: dict[str, str | None] = {}

    for i, bundle in enumerate(microbiology):
        pid = patients[i]
        time_last_specimen: str | None = None

        # Log and skip failed queries (exceptions)
        if isinstance(bundle, Exception):
            logger.error("Failed to fetch observations for patient %s: %s", pid, bundle)
            specimen_times[pid] = None
            continue

        micro_observations = []
        for entry in bundle.get("entry", []):
            resource = entry["resource"]
            if resource.get("resourceType") != "Observation":
                continue

            search_mode = entry.get("search", {}).get("mode")

            if search_mode == "match":
                micro_observations.append(resource)
                member_refs.extend(_extract_member_refs(resource))

                effective_dt = resource.get("effectiveDateTime")
                if effective_dt:
                    time_last_specimen = (
                        max(time_last_specimen, effective_dt)
                        if time_last_specimen
                        else effective_dt
                    )

                _process_matched_observation(resource, specimen_map, isolate_map)

        if micro_observations:
            fhir_data[pid] = {"observation": {"micro": micro_observations}}
            specimen_times[pid] = time_last_specimen

    _gather_included_observations(microbiology, specimen_map, isolate_map)

    return member_refs, specimen_times, fhir_data


def _process_encounter_bundles(
    patients: list[str],
    encounters: list[dict[str, Any]],
    fhir_data: dict[str, dict[str, Any]],
) -> None:
    """Process FHIR Encounter bundles and attach to fhir_data."""
    for i, bundle in enumerate(encounters):
        pid = patients[i]

        if isinstance(bundle, Exception):
            logger.error("Failed to fetch encounter for patient %s: %s", pid, bundle)
            continue

        encounter_resources = [
            entry["resource"]
            for entry in bundle.get("entry", [])
            if entry["resource"].get("resourceType") == "Encounter"
        ]

        if encounter_resources and pid in fhir_data:
            fhir_data[pid]["encounter"] = encounter_resources


def _process_patient_bundles(
    patients: list[str],
    patient_results: list[dict[str, Any]],
    fhir_data: dict[str, dict[str, Any]],
) -> None:
    """Process FHIR Patient bundles and attach to fhir_data."""
    for i, bundle in enumerate(patient_results):
        pid = patients[i]

        if isinstance(bundle, Exception):
            logger.error("Failed to fetch patient for %s: %s", pid, bundle)
            continue

        for entry in bundle.get("entry", []):
            resource = entry["resource"]
            if resource.get("resourceType") == "Patient":
                fhir_data[pid]["patient"] = resource
                break


def _gather_included_observations(
    microbiology: list[dict[str, Any]],
    specimen_map: dict[str, dict[str, Any]],
    isolate_map: dict[str, dict[str, Any]],
) -> None:
    """Attach included resource data to specimen and isolate maps."""
    for bundle in microbiology:
        if not isinstance(bundle, dict):
            continue
        for entry in bundle.get("entry", []):
            resource = entry["resource"]
            resource_type = resource.get("resourceType")
            resource_id = resource.get("id")
            search_mode = entry.get("search", {}).get("mode")

            if resource_type == "Observation" and search_mode == "include":
                if resource_id in isolate_map:
                    isolate_map[resource_id]["_entry"] = resource
            elif resource_type == "Specimen":
                if resource_id in specimen_map:
                    specimen_map[resource_id]["_entry"] = resource


async def _fetch_nested_observations(
    member_refs: list[tuple[str, dict[str, Any]]],
    fhir_endpoint: str,
    token: str,
    session: aiohttp.ClientSession,
) -> None:
    """Recursively fetch all hasMember sub-observations
    and attach to reference objects."""
    while member_refs:
        tasks = [
            query(url=f"{fhir_endpoint}/{ref}", token=token, session=session)
            for ref, _ in member_refs
        ]
        members = await asyncio.gather(*tasks, return_exceptions=True) if tasks else []

        for (_, ref_obj), member in zip(member_refs, members):
            ref_obj["_entry"] = member

        member_refs = []
        for member in members:
            if isinstance(member, Exception):
                logger.error(
                    "Failed to fetch nested observation: %s", 
                    member
                )
            else:
                member_refs.extend(_extract_member_refs(member))


async def sync_patients(config: Config) -> SyncResult:
    """
    Synchronize patient microbiology data from FHIR to DynamoDB.

    Steps:
    1. Authenticate with OAuth
    2. Fetch patient list from FHIR
    3. Check DynamoDB cache for existing patients
    4. Fetch new/updated observations from FHIR
    5. Build hierarchical data structure with specimens, isolates, methods
    6. Write new patients and update existing ones in DynamoDB

    Args:
        config: Application configuration.

    Returns:
        SyncResult with counts of processed patients.

    Raises:
        FHIRAuthError: If OAuth authentication fails.
        FHIRQueryError: If FHIR queries fail.
    """
    # Authenticate
    logger.info("Authenticating with FHIR server...")
    token = await get_oauth_token(
        auth_endpoint=config.auth_endpoint,
        client_id=config.client_id,
        secret=config.fhir_key,
    )

    timeout = aiohttp.ClientTimeout(total=300)
    session = aiohttp.ClientSession(timeout=timeout)

    try:
        # Fetch patient list
        patient_ids = []
        logger.info("Fetching patient list...")
        for patient_list_id in config.patient_list_ids:
            patient_list = await query(
                url=f"{config.fhir_endpoint}/List"
                f"?identifier={patient_list_id}"
                "&code=patients",
                token=token,
                session=session,
            )
            _patient_ids = _extract_patient_ids(patient_list)
            patient_ids.extend(_patient_ids)
            if not _patient_ids:
                logger.warning("No patients for list: %s", patient_list_id)

        logger.info("Found %d patients in lists", len(patient_ids))

        if not patient_ids:
            logger.warning("No patients found in lists")
            return SyncResult(total=0, found_in_cache=0, fetched_from_fhir=0)

        # Check DynamoDB cache for patient metadata
        found_patients, missing_ids = await get_patients_from_dynamo(
            table_name=config.dynamodb_table,
            patient_ids=patient_ids,
            region=config.aws_region,
        )

        logger.info(
            "Found %d patients in cache, %d new patients",
            len(found_patients),
            len(missing_ids),
        )

        # Build observation queries
        # _Include flag is used for efficiently returning sub-observations
        # Note that "iterate" is not currently supported in the URI
        patients = missing_ids + list(found_patients.keys())
        micro_tasks = [
            query(
                url=_build_observation_url(config.fhir_endpoint, pid),
                token=token,
                session=session,
            )
            for pid in missing_ids
        ]
        micro_tasks += [
            query(
                url=_build_observation_url(
                    config.fhir_endpoint, pid, patient.get("time_last_specimen")
                ),
                token=token,
                session=session,
            )
            for pid, patient in found_patients.items()
        ]

        # Fetch microbiology first to determine which patients have new data
        microbiology = (
            await asyncio.gather(*micro_tasks, return_exceptions=True)
            if micro_tasks else []
        )
        logger.info("Microbiology results returned from FHIR server")

        # Generate a dictionary of patient_id:fhir
        # (Restore the hierarchy from _include)
        member_refs, specimen_times, fhir_data = _process_bundles(
            patients, microbiology,
        )

        # Fetch encounters and patient demographics only for patients with data
        pids_with_data = list(fhir_data.keys())
        if pids_with_data:
            encounter_tasks = [
                query(
                    url=_build_encounter_url(
                        config.fhir_endpoint, pid,
                        found_patients.get(pid, {}).get("time_last_specimen"),
                    ),
                    token=token,
                    session=session,
                )
                for pid in pids_with_data
            ]
            patient_tasks = [
                query(
                    url=_build_patient_url(config.fhir_endpoint, pid),
                    token=token,
                    session=session,
                )
                for pid in pids_with_data
            ]

            all_results = await asyncio.gather(
                *encounter_tasks, *patient_tasks, return_exceptions=True,
            )
            encounter_results = list(all_results[:len(encounter_tasks)])
            patient_results = list(all_results[len(encounter_tasks):])
            logger.info("Encounter and patient results returned from FHIR server")

            _process_encounter_bundles(pids_with_data, encounter_results, fhir_data)
            _process_patient_bundles(pids_with_data, patient_results, fhir_data)

        # Gather sub-observations and modify the fhir_data object
        await _fetch_nested_observations(
            member_refs, config.fhir_endpoint, token, session
        )
    finally:
        await session.close()

    new_patients = [
        pid for pid in missing_ids 
        if fhir_data.get(pid, {})
    ]
    # Update FHIR data for existing patients
    patients_with_updates = [
        pid for pid in found_patients
        if fhir_data.get(pid, {})
    ]
    existing_fhir: dict[str, dict[str, Any]] = {}
    if patients_with_updates:
        s3_paths = [
            found_patients[pid]["fhir_s3_path"]
            for pid in patients_with_updates
            if "fhir_s3_path" in found_patients[pid]
        ]
        if s3_paths:
            logger.info("Fetching %d patients from S3 for merge...", len(s3_paths))
            s3_data = await get_fhir_from_s3(
                bucket=config.s3_bucket,
                s3_paths=s3_paths,
                region=config.aws_region,
            )
            for pid in patients_with_updates:
                s3_path = found_patients[pid].get("fhir_s3_path")
                if s3_path and s3_path in s3_data:
                    existing_fhir[pid] = s3_data[s3_path]

    # Merge existing FHIR data for cached patients with updates
    for pid, existing in existing_fhir.items():
        existing["observation"]["micro"].extend(
            fhir_data[pid]["observation"]["micro"]
        )
        new_encounter_ids = set(e['id'] for e in fhir_data[pid].get("encounter", []))
        existing_encounter_ids = set(e['id'] for e in existing.get("encounter", []))

        # Take newest encounter info
        existing["encounter"] = [
            e for e in existing.get("encounter", [])
            if e['id'] in existing_encounter_ids - new_encounter_ids
        ]
        existing["encounter"].extend(fhir_data[pid].get("encounter", []))

        # Always use latest patient demographics
        if "patient" in fhir_data[pid]:
            existing["patient"] = fhir_data[pid]["patient"]

        fhir_data[pid] = existing


    # Write FHIR data to S3
    logger.info(
        "Writing %d patients to S3 (%d new, %d updates)...",
        len(fhir_data.keys()),
        len(new_patients),
        len(patients_with_updates),
    )
    s3_paths = await write_fhir_to_s3(
        bucket=config.s3_bucket,
        patient_fhir=fhir_data,
        region=config.aws_region,
    )

    # Notify biogram queue of new/modified patients
    if s3_paths:
        logger.info("Sending %d S3 paths to SQS...", len(s3_paths))
        sqs_result = await send_s3_paths_to_sqs(
            queue_url=config.sqs_queue_url,
            bucket=config.s3_bucket,
            s3_paths=s3_paths,
            region=config.aws_region,
        )
        if sqs_result["failure_count"]:
            logger.warning(
                "Failed to send %d messages to SQS",
                sqs_result["failure_count"],
            )

    # Build metadata for DynamoDB (s3_path, version, time_last_specimen)
    patient_metadata: dict[str, dict[str, Any]] = {}
    for pid in fhir_data:
        patient_metadata[pid] = {
            "fhir_s3_path": s3_paths.get(pid),
            "version": found_patients.get(pid, {}).get("version", 0),
            "time_last_specimen": specimen_times.get(pid),
        }

    # Write metadata to DynamoDB
    logger.info("Writing metadata to DynamoDB...")
    results = await write_patients_to_dynamo(
        table_name=config.dynamodb_table,
        patient_metadata=patient_metadata,
        region=config.aws_region,
    )
    logger.info("Wrote %d patients", results["success_count"])

    if results["failed"]:
        logger.warning(
            "Failed to write %d patients due to conflicts:",
            results["failure_count"],
        )
        for failed in results["failed"]:
            logger.warning(
                "  - Patient %s: %s", failed.get("patient_id"), failed.get("error")
            )

    return SyncResult(
        total=len(patient_ids),
        found_in_cache=len(found_patients),
        fetched_from_fhir=len(missing_ids),
    )


def main() -> int:
    """Main entry point."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    try:
        config = Config.from_env()
    except ValueError as e:
        logger.error("Configuration error: %s", e)
        return 1

    try:
        results = asyncio.run(sync_patients(config))
    except FHIRAuthError as e:
        logger.error("Authentication failed: %s", e)
        return 1
    except FHIRQueryError as e:
        logger.error("FHIR query failed: %s", e)
        return 1
    except Exception as e:
        logger.exception("Unexpected error: %s", e)
        return 1

    logger.info("=" * 60)
    logger.info("Completed!")
    logger.info("=" * 60)
    logger.info("Total patients: %d", results.total)
    logger.info("Found in DynamoDB cache: %d", results.found_in_cache)
    logger.info("Fetched from FHIR: %d", results.fetched_from_fhir)
    logger.info("=" * 60)

    return 0


if __name__ == "__main__":
    sys.exit(main())
