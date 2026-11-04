
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


REQUIRED_COLUMNS = {
    "expiry_date",
    "strike",
    "option_type",
    "trade_date",
    "open_interest",
    "volume",
    "premium",
    "snapshot_present",
    "previous_session_present",
    "oi_change",
    "oi_change_pct",
    "oi_direction",
    "oi_streak",
    "oi_segment",
    "cumulative_oi_change",
}


REPORT_COLUMNS = [
    "trade_date",
    "expiry_date",
    "strike",
    "option_type",
    "open_interest",
    "oi_change",
    "oi_change_pct",
    "cumulative_oi_change",
    "oi_direction",
    "oi_streak",
    "oi_segment",
    "volume",
    "premium",
    "snapshot_present",
    "previous_session_present",
    "data_status",
]


@dataclass(frozen=True)
class MultiDayOITrendReport:
    trade_date: str
    expiry_date: str | None
    contracts: pd.DataFrame
    direction_summary: pd.DataFrame


class MultiDayOITrendReportService:
    """Build descriptive contract-level OI trend reports."""

    def build_contract_report(
        self,
        history: pd.DataFrame,
        trade_date: str | None = None,
        expiry_date: str | None = None,
    ) -> pd.DataFrame:
        self._validate_history(history)

        df = history.copy()

        df["trade_date"] = (
            df["trade_date"].astype(str)
        )

        df["expiry_date"] = (
            df["expiry_date"].astype(str)
        )

        if trade_date is None:
            trade_date = df["trade_date"].max()
        else:
            trade_date = pd.Timestamp(
                trade_date
            ).strftime("%Y-%m-%d")

        df = df[
            df["trade_date"] == trade_date
        ].copy()

        if expiry_date is not None:
            expiry_date = pd.Timestamp(
                expiry_date
            ).strftime("%Y-%m-%d")

            df = df[
                df["expiry_date"] == expiry_date
            ].copy()

        if df.empty:
            return pd.DataFrame(
                columns=REPORT_COLUMNS
            )

        df["data_status"] = df[
            "snapshot_present"
        ].map(
            {
                True: "PRESENT",
                False: "MISSING",
            }
        )

        report = df[REPORT_COLUMNS].copy()

        report = report.sort_values(
            ["option_type", "strike"],
            ascending=[True, True],
        ).reset_index(drop=True)

        return report

    def build_direction_summary(
        self,
        contract_report: pd.DataFrame,
    ) -> pd.DataFrame:
        required = {
            "oi_direction",
            "open_interest",
            "oi_change",
            "volume",
            "snapshot_present",
        }

        missing = required.difference(
            contract_report.columns
        )

        if missing:
            raise ValueError(
                "Contract report is missing columns: "
                + ", ".join(sorted(missing))
            )

        directions = [
            "BUILDUP",
            "UNWINDING",
            "NO_CHANGE",
            "NO_DATA",
        ]

        rows = []

        for direction in directions:
            group = contract_report[
                contract_report["oi_direction"]
                == direction
            ]

            rows.append(
                {
                    "oi_direction": direction,
                    "contract_count": len(group),
                    "present_contracts": int(
                        group["snapshot_present"].sum()
                    ),
                    "total_open_interest": (
                        group["open_interest"].sum(
                            min_count=1
                        )
                    ),
                    "total_oi_change": (
                        group["oi_change"].sum(
                            min_count=1
                        )
                    ),
                    "total_volume": (
                        group["volume"].sum(
                            min_count=1
                        )
                    ),
                }
            )

        return pd.DataFrame(rows)

    def build_report(
        self,
        history: pd.DataFrame,
        trade_date: str | None = None,
        expiry_date: str | None = None,
    ) -> MultiDayOITrendReport:
        contracts = self.build_contract_report(
            history=history,
            trade_date=trade_date,
            expiry_date=expiry_date,
        )

        if contracts.empty:
            raise ValueError(
                "No option contracts found for the "
                "requested date and expiry."
            )

        selected_date = str(
            contracts["trade_date"].iloc[0]
        )

        selected_expiry = (
            str(contracts["expiry_date"].iloc[0])
            if expiry_date is not None
            else None
        )

        summary = self.build_direction_summary(
            contracts
        )

        return MultiDayOITrendReport(
            trade_date=selected_date,
            expiry_date=selected_expiry,
            contracts=contracts,
            direction_summary=summary,
        )

    @staticmethod
    def _validate_history(
        history: pd.DataFrame,
    ) -> None:
        if not isinstance(history, pd.DataFrame):
            raise TypeError(
                "History must be a pandas DataFrame."
            )

        missing = REQUIRED_COLUMNS.difference(
            history.columns
        )

        if missing:
            raise ValueError(
                "Multi-day option history is missing "
                "columns: "
                + ", ".join(sorted(missing))
            )