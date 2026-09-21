from __future__ import annotations

import tempfile
from pathlib import Path
import pandas as pd

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Response,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session
from sqlalchemy import select

from backend.models.exchange_security import ExchangeSecurity
from backend.auth.dependencies import get_current_user
from backend.database import get_db
from backend.models.user import User
from backend.schemas.mtf_schema import (
    ClientRiskItem,
    MTFDashboardResponse,
    MTFStockMasterItem,
    MTFUploadResponse,
    SymbolExposureItem,
)
from backend.schemas.upload_dataset_schema import UploadHistoryItem
from backend.services.nfo_security_service import NFOSecurityService
from backend.services.persistent_upload_service import PersistentUploadService
from backend.services.web_mtf_service import WebMTFService
from backend.services.web_mtf_stock_master_service import (
    WebMTFStockMasterService,
)

from core.services.master_import_service import MasterImportService
from core.services.snapshot_service import SnapshotService


router = APIRouter(
    prefix="/api/mtf",
    tags=["MTF Dashboard"],
)


# ============================================================================
# Dataset Types
# ============================================================================

# We intentionally keep this local for now.
#
# PersistentUploadService already accepts dataset_type as a string, so this
# does NOT require a database/model migration just to introduce NFO storage.
NFO_DATASET_TYPE = "nfo"


# ============================================================================
# MTF Restore
# ============================================================================


def _restore(
    db: Session,
    user_id: int,
) -> bool:
    """
    Restore the active MTF dataset into WebMTFService cache.

    The existing MTF dashboard depends on WebMTFService._datasets.
    """

    restored = PersistentUploadService.restore_cache(
        db,
        user_id=user_id,
        dataset_type=PersistentUploadService.MTF,
        cache=WebMTFService._datasets,
        lock=WebMTFService._lock,
    )

    if not restored:
        return False

    with WebMTFService._lock:
        dataframe = WebMTFService._datasets[user_id].copy()

    enriched = WebMTFService._enrich_cap_category(
        dataframe
    )

    with WebMTFService._lock:
        WebMTFService._datasets[user_id] = enriched

    return True


# ============================================================================
# NFO Restore
# ============================================================================


def _restore_nfo_dataframe(
    db: Session,
    user_id: int,
):
    """
    Restore the active persisted NFO dataframe.

    Returns:
        pandas.DataFrame | None
    """

    return PersistentUploadService.restore_dataframe(
        db,
        user_id=user_id,
        dataset_type=NFO_DATASET_TYPE,
    )


def _build_nfo_service(
    db: Session,
    user_id: int,
) -> NFOSecurityService | None:
    """
    Build the authoritative NSE F&O security service.

    Priority:
    1. Persisted user NFO dataset, when available.
    2. PostgreSQL exchange_securities NFO dataset.

    The second path is used because the current MTF upload UI does not
    require a separate NFO upload, while the daily NSE F&O data is already
    imported into exchange_securities.
    """

    # ------------------------------------------------------------------
    # 1. Try the persisted NFO dataset first
    # ------------------------------------------------------------------
    dataframe = _restore_nfo_dataframe(
        db,
        user_id,
    )

    # ------------------------------------------------------------------
    # 2. If no persisted NFO dataset exists, use exchange_securities
    # ------------------------------------------------------------------
    if dataframe is None or dataframe.empty:
        rows = db.execute(
            select(ExchangeSecurity)
            .where(
                ExchangeSecurity.source_type == "nse_fo",
            )
            .order_by(
                ExchangeSecurity.trading_date.desc(),
                ExchangeSecurity.id.desc(),
            )
        ).scalars().all()

        if not rows:
            return None

        symbols: list[str] = []

        for row in rows:
            symbol = str(row.symbol or "").strip().upper()

            if symbol:
                symbols.append(symbol)

        # Remove duplicates while preserving order.
        symbols = list(dict.fromkeys(symbols))

        if not symbols:
            return None

        # NFOSecurityService only needs the authoritative NSE F&O
        # security-symbol list for status() classification.
        dataframe = pd.DataFrame(
            {
                "SYMBOL": symbols,
            }
        )

    if dataframe.empty:
        return None

    temp_path: str | None = None

    try:
        # --------------------------------------------------------------
        # Create temporary CSV in the canonical NFO format
        # --------------------------------------------------------------
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".csv",
            prefix="finance_utility_suite_nfo_",
            delete=False,
            encoding="utf-8-sig",
            newline="",
        ) as temp_file:
            dataframe.to_csv(
                temp_file,
                index=False,
            )
            temp_path = temp_file.name

        # --------------------------------------------------------------
        # Let the canonical NFO service parse the file
        # --------------------------------------------------------------
        return NFOSecurityService.from_file(
            temp_path
        )

    finally:
        if temp_path is not None:
            try:
                Path(temp_path).unlink(
                    missing_ok=True
                )
            except Exception:
                pass


# ============================================================================
# Upload
# ============================================================================


@router.post(
    "/upload",
    response_model=MTFUploadResponse,
)
async def upload_mtf_file(
    file: UploadFile = File(...),
    nfo_file: UploadFile | None = File(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """
    Upload MTF data and optionally upload the daily NFO file.

    Form fields:

        file      -> MTF upload
        nfo_file  -> optional NSE F&O file

    Existing clients that only send `file` continue to work.
    """

    try:
        # ==============================================================
        # 1. Prepare MTF dataframe
        # ==============================================================

        web_dataframe = await WebMTFService.prepare_upload(
            file
        )

        # ==============================================================
        # 2. Store MTF dataframe in Web cache
        # ==============================================================

        with WebMTFService._lock:
            WebMTFService._datasets[
                current_user.id
            ] = web_dataframe

        # ==============================================================
        # 3. Persist MTF dataframe
        # ==============================================================

        PersistentUploadService.save_dataframe(
            db,
            user_id=current_user.id,
            dataset_type=PersistentUploadService.MTF,
            filename=file.filename or "mtf-upload",
            content_type=file.content_type,
            dataframe=web_dataframe,
        )

        # ==============================================================
        # 4. Optional NFO upload
        # ==============================================================

        if nfo_file is not None:
            nfo_content = await nfo_file.read()

            if not nfo_content:
                raise ValueError(
                    "The uploaded NFO file is empty."
                )

            nfo_filename = (
                nfo_file.filename
                or "nfo-upload.csv"
            )

            # ----------------------------------------------------------
            # Parse NFO file using canonical service first.
            #
            # This validates that the uploaded file is actually
            # compatible with NFOSecurityService.
            # ----------------------------------------------------------

            nfo_temp_path: str | None = None

            try:
                suffix = Path(
                    nfo_filename
                ).suffix.lower()

                if suffix not in {
                    ".csv",
                    ".txt",
                }:
                    suffix = ".csv"

                with tempfile.NamedTemporaryFile(
                    mode="wb",
                    suffix=suffix,
                    prefix="finance_utility_suite_nfo_upload_",
                    delete=False,
                ) as temp_file:
                    temp_file.write(
                        nfo_content
                    )
                    nfo_temp_path = temp_file.name

                # Validate/parse the uploaded NFO.
                NFOSecurityService.from_file(
                    nfo_temp_path
                )

            finally:
                if nfo_temp_path is not None:
                    try:
                        Path(
                            nfo_temp_path
                        ).unlink(
                            missing_ok=True
                        )
                    except OSError:
                        pass

            # ----------------------------------------------------------
            # Re-read into dataframe for persistence.
            #
            # We use pandas here only for persistence. The canonical
            # NFOSecurityService remains responsible for NFO validation.
            # ----------------------------------------------------------

            import pandas as pd
            from io import BytesIO

            if suffix == ".txt":
                try:
                    nfo_dataframe = pd.read_csv(
                        BytesIO(nfo_content)
                    )
                except Exception as error:
                    raise ValueError(
                        f"Unable to read NFO file "
                        f"'{nfo_filename}': {error}"
                    ) from error
            else:
                try:
                    nfo_dataframe = pd.read_csv(
                        BytesIO(nfo_content)
                    )
                except Exception as error:
                    raise ValueError(
                        f"Unable to read NFO file "
                        f"'{nfo_filename}': {error}"
                    ) from error

            if (
                nfo_dataframe is None
                or nfo_dataframe.empty
            ):
                raise ValueError(
                    "The uploaded NFO file contains no records."
                )

            # ----------------------------------------------------------
            # Persist NFO as its own dataset.
            #
            # This does NOT replace the active MTF dataset.
            # ----------------------------------------------------------

            PersistentUploadService.save_dataframe(
                db,
                user_id=current_user.id,
                dataset_type=NFO_DATASET_TYPE,
                filename=nfo_filename,
                content_type=nfo_file.content_type,
                dataframe=nfo_dataframe,
            )

        # ==============================================================
        # 5. Convert Web dataframe back to canonical MTF columns
        # ==============================================================
        #
        # MasterImportService expects canonical MTF identifiers.
        # The existing route already follows this conversion.
        # ==============================================================
        canonical_dataframe = web_dataframe.rename(
            columns={
                "ACCOUNTID": "AccountId",
                "SYMBOL": "Symbol",
                "NETVALUE": "NetValue",
                "NETQTY": "NetQty",
                "MARKTOMARKET": "MarkToMarket",
            }
        )

        # ==============================================================
        # 6. Create Enterprise RMS snapshot
        # ==============================================================

        import_result = (
            MasterImportService.import_dataframe(
                canonical_dataframe,
                source_name=(
                    file.filename
                    or "mtf-upload"
                ),
            )
        )

        # ==============================================================
        # 7. Retrieve snapshot metadata
        # ==============================================================

        snapshot_service = SnapshotService()

        snapshot = (
            snapshot_service.repository.get_metadata(
                import_result.snapshot_id
            )
        )

        if snapshot is None:
            raise ValueError(
                "MTF upload succeeded, but the Enterprise RMS "
                "snapshot could not be retrieved."
            )

        # ==============================================================
        # 8. Build existing Web MTF dashboard
        # ==============================================================

        dashboard = WebMTFService.dashboard(
            user_id=current_user.id
        )

        # ==============================================================
        # 9. Return dashboard + snapshot
        # ==============================================================

        return {
            "dashboard": dashboard,
            "snapshot": {
                "snapshot_id": snapshot.snapshot_id,
                "business_date": snapshot.business_date,
                "filename": snapshot.filename,
                "records": snapshot.records,
                "clients": snapshot.clients,
                "symbols": snapshot.symbols,
                "total_exposure": (
                    snapshot.total_exposure
                ),
                "total_mtm": snapshot.total_mtm,
                "risk_score": snapshot.risk_score,
                "health": snapshot.health,
            },
        }

    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


# ============================================================================
# Dashboard
# ============================================================================


@router.get(
    "/dashboard",
    response_model=MTFDashboardResponse,
)
def get_mtf_dashboard(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """
    Return the existing MTF dashboard.
    """

    if not _restore(
        db,
        current_user.id,
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No saved MTF upload was found.",
        )

    return WebMTFService.dashboard(
        user_id=current_user.id
    )


# ============================================================================
# Client Risk
# ============================================================================


@router.get(
    "/client-risk",
    response_model=list[ClientRiskItem],
)
def get_client_risk(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    """
    Return account-level MTF risk.
    """

    if not _restore(
        db,
        current_user.id,
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No saved MTF upload was found.",
        )

    return WebMTFService.client_risk(
        user_id=current_user.id
    )


# ============================================================================
# Symbol Exposure
# ============================================================================


@router.get(
    "/symbol-exposure",
    response_model=list[SymbolExposureItem],
)
def get_symbol_exposure(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    """
    Return symbol-level MTF exposure.
    """

    if not _restore(
        db,
        current_user.id,
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No saved MTF upload was found.",
        )

    return WebMTFService.symbol_exposure(
        user_id=current_user.id
    )


# ============================================================================
# MTF Stock Master
# ============================================================================


@router.get(
    "/stock-master",
    response_model=list[MTFStockMasterItem],
)
def get_mtf_stock_master(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    """
    Return the enriched account-wise MTF Stock Master.

    Data sources:

        1. Active MTF upload
        2. Exchange Security Master
        3. Active NFO dataset, when available
        4. Funded Stocks.csv
        5. Stock Master cache

    Every MTF row is preserved.
    Duplicate AccountId + Symbol rows are preserved.
    """

    # --------------------------------------------------------------
    # Restore active MTF upload
    # --------------------------------------------------------------

    if not _restore(
        db,
        current_user.id,
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No saved MTF upload was found.",
        )

    # --------------------------------------------------------------
    # Get MTF dataframe
    # --------------------------------------------------------------

    with WebMTFService._lock:
        dataframe = WebMTFService._datasets[
            current_user.id
        ].copy()

    # --------------------------------------------------------------
    # Restore active NFO dataset
    # --------------------------------------------------------------

    nfo_service = _build_nfo_service(
        db,
        current_user.id,
    )

    # --------------------------------------------------------------
    # Build enriched Stock Master
    # --------------------------------------------------------------
    #
    # WebMTFStockMasterService already supports:
    #
    #     nfo_file
    #     nfo_service
    #
    # and uses the supplied NFO service as the authoritative source
    # for NSE F&O classification. :contentReference[oaicite:2]{index=2}
    # --------------------------------------------------------------

    return WebMTFStockMasterService.build(
        dataframe,
        nfo_service=nfo_service,
    )


# ============================================================================
# MTF Upload History
# ============================================================================


@router.get(
    "/uploads",
    response_model=list[UploadHistoryItem],
)
def mtf_upload_history(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Return MTF upload history.

    NFO history is intentionally kept separate from this endpoint.
    """

    return PersistentUploadService.list_history(
        db,
        user_id=current_user.id,
        dataset_type=PersistentUploadService.MTF,
    )


# ============================================================================
# Activate Historical MTF Upload
# ============================================================================


@router.post(
    "/uploads/{upload_id}/activate",
    response_model=MTFDashboardResponse,
)
def activate_mtf_upload(
    upload_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """
    Activate a historical MTF upload.
    """

    try:
        PersistentUploadService.activate(
            db,
            user_id=current_user.id,
            dataset_type=PersistentUploadService.MTF,
            upload_id=upload_id,
        )

        PersistentUploadService.clear_cache(
            user_id=current_user.id,
            cache=WebMTFService._datasets,
            lock=WebMTFService._lock,
        )

        _restore(
            db,
            current_user.id,
        )

        return WebMTFService.dashboard(
            user_id=current_user.id
        )

    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error


# ============================================================================
# Delete Historical MTF Upload
# ============================================================================


@router.delete(
    "/uploads/{upload_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_mtf_upload(
    upload_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """
    Delete an MTF upload.
    """

    try:
        PersistentUploadService.delete(
            db,
            user_id=current_user.id,
            dataset_type=PersistentUploadService.MTF,
            upload_id=upload_id,
        )

        PersistentUploadService.clear_cache(
            user_id=current_user.id,
            cache=WebMTFService._datasets,
            lock=WebMTFService._lock,
        )

        return Response(
            status_code=status.HTTP_204_NO_CONTENT
        )

    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error