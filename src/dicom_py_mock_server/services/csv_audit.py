"""CSV Audit Logging Subsystem for C-STORE Association Tracking."""

import csv
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, TextIO

from pynetdicom import evt

from dicom_py_mock_server.config import config
from dicom_py_mock_server.logging_config import get_logger

logger = get_logger(__name__)

StatusType = Literal["Accepted", "Rejected", "No Connection", "Dropped"]


@dataclass
class CStoreAuditRecord:
    """Audit record for an individual C-STORE SOP instance transfer."""

    date: str  # YYYYMMDD
    time: str  # HHMMSS
    destination_ae: str
    status: StatusType
    patient_name: str
    patient_id: str
    accession_number: str
    study_uid: str
    series_uid: str
    instance_uid: str
    transfer_rate_kbps: float = 0.0


@dataclass
class CStoreAuditSession:
    """Manages an association C-STORE audit session and persists CSV logs."""

    destination_ae: str
    csv_dir: Path | str = field(default_factory=lambda: getattr(config, "csv_path", "./csv"))
    start_time: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    records: list[CStoreAuditRecord] = field(default_factory=list)
    total_bytes: int = 0

    CSV_HEADER: list[str] = field(
        default_factory=lambda: [
            "Date",
            "Time",
            "Destination AE",
            "Status",
            "Patient Name",
            "Patient ID",
            "Accession Number",
            "Study UID",
            "Series UID",
            "Instance UID",
            "Transfer Rate kb/s",
        ]
    )

    def add_record(
        self,
        status: StatusType,
        patient_name: str = "",
        patient_id: str = "",
        accession_number: str = "",
        study_uid: str = "",
        series_uid: str = "",
        instance_uid: str = "",
        instance_bytes: int = 0,
        transfer_rate_kbps: float = 0.0,
    ) -> CStoreAuditRecord:
        """Record a single C-STORE transfer."""
        now = datetime.now(timezone.utc)
        record = CStoreAuditRecord(
            date=now.strftime("%Y%m%d"),
            time=now.strftime("%H%M%S"),
            destination_ae=self.destination_ae,
            status=status,
            patient_name=patient_name,
            patient_id=patient_id,
            accession_number=accession_number,
            study_uid=study_uid,
            series_uid=series_uid,
            instance_uid=instance_uid,
            transfer_rate_kbps=transfer_rate_kbps,
        )
        self.records.append(record)
        self.total_bytes += instance_bytes
        return record

    def _create_file(self, csv_dir: Path) -> TextIO:
        """Create the file for this association, named after its start time and AE title."""
        # The AE title comes from the peer, so keep only characters that are safe in a file name
        ae_clean = re.sub(r"[^A-Za-z0-9_.-]", "_", self.destination_ae.strip()) or "UNKNOWN_AE"
        base = f"{self.start_time.strftime('%Y%m%d%H%M%S')}_{ae_clean}"
        number = 1
        while True:
            name = f"{base}.csv" if number == 1 else f"{base}_{number}.csv"
            try:
                return open(csv_dir / name, mode="x", newline="", encoding="utf-8")
            except FileExistsError:
                number += 1

    def write_csv(self, file_path: Path | str | None = None) -> Path:
        """Write session audit records to a CSV file.

        Without an explicit path, a new file is always created: a second association in the same second
        gets a numbered name instead of overwriting the first one.
        """
        csv_dir = Path(self.csv_dir)
        csv_dir.mkdir(parents=True, exist_ok=True)

        if file_path is None:
            file = self._create_file(csv_dir)
            file_path = Path(file.name)
        else:
            file_path = Path(file_path)
            file = open(file_path, mode="w", newline="", encoding="utf-8")

        with file as f:
            writer = csv.writer(f)
            writer.writerow(self.CSV_HEADER)
            for r in self.records:
                writer.writerow(
                    [
                        r.date,
                        r.time,
                        r.destination_ae,
                        r.status,
                        r.patient_name,
                        r.patient_id,
                        r.accession_number,
                        r.study_uid,
                        r.series_uid,
                        r.instance_uid,
                        f"{r.transfer_rate_kbps:.2f}",
                    ]
                )

        logger.info("cstore_audit_csv_written", path=str(file_path), record_count=len(self.records))
        return file_path


SUCCESS_STATUSES = (0x0000, 0xB000, 0xB006, 0xB007)


class CStoreAuditor:
    """Records the C-STORE transfers of one association and writes them to a CSV file at the end.

    For outgoing transfers, bind ``handlers`` to the association and pass the datasets to be sent: every
    one of them gets a row, including those that were never answered. For incoming transfers, call
    ``record`` for each stored instance. Use as a context manager or call ``finish``.

    Auditing never raises, so that it cannot break a transfer. An empty csv_path setting disables it.
    """

    def __init__(self, destination_ae: str, datasets: Sequence[Any] = (), connected: bool = False) -> None:
        self._session = CStoreAuditSession(destination_ae=str(destination_ae or ""))
        self._pending = {str(getattr(ds, "SOPInstanceUID", "")): ds for ds in datasets}
        self._requests: dict[int, tuple[str, float, int]] = {}
        self._connected = connected
        self._rejected = False
        self._finished = False
        self._last_activity = time.perf_counter()

    @property
    def handlers(self) -> list[tuple[Any, Any]]:
        """Return the pynetdicom event handlers that observe an outgoing association."""
        return [
            (evt.EVT_ESTABLISHED, self._on_established),
            (evt.EVT_REJECTED, self._on_rejected),
            (evt.EVT_DIMSE_SENT, self._on_message_sent),
            (evt.EVT_DIMSE_RECV, self._on_message_received),
        ]

    def __enter__(self) -> "CStoreAuditor":
        return self

    def __exit__(self, *_: object) -> None:
        self.finish()

    def _on_established(self, event: evt.Event) -> None:
        self._connected = True

    def _on_rejected(self, event: evt.Event) -> None:
        self._rejected = True

    def _on_message_sent(self, event: evt.Event) -> None:
        if type(event.message).__name__ == "C_STORE_RQ":
            command = event.message.command_set
            size = event.message.data_set.getbuffer().nbytes
            self._requests[command.MessageID] = (str(command.AffectedSOPInstanceUID), time.perf_counter(), size)

    def _on_message_received(self, event: evt.Event) -> None:
        # The message is not converted to its specific type yet, so identify C-STORE-RSP by its command
        command = event.message.command_set
        if command.get("CommandField") != 0x8001:
            return
        request = self._requests.pop(command.MessageIDBeingRespondedTo, None)
        if request:
            sop_uid, started, size = request
            dataset = self._pending.pop(sop_uid, None)
            self.record(dataset, command.Status, size, started=started, instance_uid=sop_uid)

    def record(
        self, dataset: Any, status: int, instance_bytes: int, started: float | None = None, instance_uid: str = ""
    ) -> None:
        """Add a completed transfer. Without a start time, it is measured from the previous activity."""
        now = time.perf_counter()
        seconds = now - (self._last_activity if started is None else started)
        self._last_activity = now
        self._add(
            dataset,
            "Accepted" if status in SUCCESS_STATUSES else "Rejected",
            instance_bytes,
            instance_bytes * 8 / 1000 / seconds if seconds > 0 else 0.0,
            instance_uid,
        )

    def _add(
        self, dataset: Any, status: StatusType, instance_bytes: int = 0, rate: float = 0.0, instance_uid: str = ""
    ) -> None:
        try:
            self._session.add_record(
                status=status,
                patient_name=str(getattr(dataset, "PatientName", "")),
                patient_id=str(getattr(dataset, "PatientID", "")),
                accession_number=str(getattr(dataset, "AccessionNumber", "")),
                study_uid=str(getattr(dataset, "StudyInstanceUID", "")),
                series_uid=str(getattr(dataset, "SeriesInstanceUID", "")),
                instance_uid=instance_uid or str(getattr(dataset, "SOPInstanceUID", "")),
                instance_bytes=instance_bytes,
                transfer_rate_kbps=rate,
            )
        except Exception as exc:
            logger.warning("cstore_audit_record_failed", error=str(exc))

    def finish(self) -> None:
        """Add a row for every instance without an answer, then write the file if there is anything to report."""
        if self._finished:
            return
        self._finished = True
        # Connected but unanswered means that the transfer was cut short
        status: StatusType = "Dropped" if self._connected else "Rejected" if self._rejected else "No Connection"
        for dataset in self._pending.values():
            self._add(dataset, status)
        self._pending = {}
        if not self._session.records or not str(self._session.csv_dir).strip():
            return
        try:
            self._session.write_csv()
        except Exception as exc:
            logger.error("cstore_audit_csv_failed", csv_dir=str(self._session.csv_dir), error=str(exc))
