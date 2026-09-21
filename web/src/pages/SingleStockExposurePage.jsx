import React, { useMemo, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  FormControl,
  MenuItem,
  Select,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from "@mui/material";

import RefreshIcon from "@mui/icons-material/Refresh";
import DownloadIcon from "@mui/icons-material/Download";
import { useQuery } from "@tanstack/react-query";

import { fetchSingleStockExposure } from "../api/singleStockExposureApi";

const RUPEE = "\u20B9";
const EM_DASH = "\u2014";

const STICKY_ACCOUNT_WIDTH = 125;
const STICKY_SYMBOL_WIDTH = 115;

const formatCurrency = (value) => {
  if (value === null || value === undefined || value === "") {
    return EM_DASH;
  }

  const number = Number(value);

  if (!Number.isFinite(number)) {
    return EM_DASH;
  }

  return `${RUPEE}${number.toLocaleString("en-IN", {
    maximumFractionDigits: 0,
  })}`;
};

const formatPercent = (value) => {
  if (value === null || value === undefined || value === "") {
    return EM_DASH;
  }

  const number = Number(value);

  if (!Number.isFinite(number)) {
    return EM_DASH;
  }

  return `${number.toFixed(1)}%`;
};

const statusColor = (status) => {
  switch (status) {
    case "Breach":
      return "#ff4d4f";

    case "Unclassified":
      return "#ffb020";

    case "Within Limit":
      return "#4ade80";

    default:
      return "inherit";
  }
};

export default function SingleStockExposurePage() {
  const [statusFilter, setStatusFilter] = useState("All");
  const [rowsPerPage, setRowsPerPage] = useState(10);
  const [page, setPage] = useState(1);

  const {
    data,
    isLoading,
    isError,
    error,
    refetch,
  } = useQuery({
    queryKey: ["single-stock-exposure"],
    queryFn: fetchSingleStockExposure,
    staleTime: 0,
  });

  const records = data?.records || [];

  /*
   * ------------------------------------------------------------
   * Filter
   * ------------------------------------------------------------
   */
  const filteredRecords = useMemo(() => {
    if (statusFilter === "All") {
      return records;
    }

    return records.filter(
      (row) => row["Overall Status"] === statusFilter,
    );
  }, [records, statusFilter]);

  /*
   * ------------------------------------------------------------
   * Pagination
   * ------------------------------------------------------------
   */
  const totalPages = Math.max(
    1,
    Math.ceil(filteredRecords.length / rowsPerPage),
  );

  const currentPage = Math.min(page, totalPages);

  const paginatedRecords = useMemo(() => {
    const startIndex =
      (currentPage - 1) * rowsPerPage;

    return filteredRecords.slice(
      startIndex,
      startIndex + rowsPerPage,
    );
  }, [
    filteredRecords,
    currentPage,
    rowsPerPage,
  ]);

  /*
   * ------------------------------------------------------------
   * CSV Export
   *
   * Exports all records matching the current status filter.
   * ------------------------------------------------------------
   */
  const exportToCsv = () => {
    if (filteredRecords.length === 0) {
      return;
    }

    const columns = [
      ["Account", "AccountId"],
      ["Symbol", "Symbol"],
      ["Category", "Stock Category"],
      ["Exposure", "Exposure"],
      ["Client Limit", "Client Limit"],
      ["Client %", "Client Utilization %"],
      ["Client Status", "Client Status"],
      ["Member Exposure", "Member Exposure"],
      ["Member Limit", "Member Limit"],
      ["Member %", "Member Utilization %"],
      ["Member Status", "Member Status"],
      ["Overall", "Overall Status"],
    ];

    const escapeCsvValue = (value) => {
      if (
        value === null ||
        value === undefined
      ) {
        return "";
      }

      const text = String(value);

      if (
        text.includes(",") ||
        text.includes('"') ||
        text.includes("\n") ||
        text.includes("\r")
      ) {
        return `"${text.replace(/"/g, '""')}"`;
      }

      return text;
    };

    const formatCsvValue = (key, value) => {
      if (
        value === null ||
        value === undefined ||
        value === ""
      ) {
        return "";
      }

      if (
        key === "Exposure" ||
        key === "Client Limit" ||
        key === "Member Exposure" ||
        key === "Member Limit"
      ) {
        const number = Number(value);

        return Number.isFinite(number)
          ? number.toFixed(2)
          : "";
      }

      if (
        key === "Client Utilization %" ||
        key === "Member Utilization %"
      ) {
        const number = Number(value);

        return Number.isFinite(number)
          ? number.toFixed(2)
          : "";
      }

      return value;
    };

    const header = columns
      .map(([label]) =>
        escapeCsvValue(label),
      )
      .join(",");

    const rows = filteredRecords.map((row) =>
      columns
        .map(([, key]) =>
          escapeCsvValue(
            formatCsvValue(key, row[key]),
          ),
        )
        .join(","),
    );

    /*
     * UTF-8 BOM allows Excel to correctly
     * recognize the CSV encoding.
     */
    const csvContent =
      `\uFEFF${header}\n${rows.join("\n")}`;

    const blob = new Blob([csvContent], {
      type: "text/csv;charset=utf-8;",
    });

    const url = URL.createObjectURL(blob);

    const link = document.createElement("a");

    link.href = url;

    const date = new Date()
      .toISOString()
      .slice(0, 10);

    const filterName =
      statusFilter === "All"
        ? "All"
        : statusFilter.replace(/\s+/g, "_");

    link.download =
      `single_stock_exposure_${filterName}_${date}.csv`;

    document.body.appendChild(link);

    link.click();

    document.body.removeChild(link);

    URL.revokeObjectURL(url);
  };

  const summary = data?.summary || {};

  /*
   * ------------------------------------------------------------
   * Event handlers
   * ------------------------------------------------------------
   */
  const handleStatusChange = (event) => {
    setStatusFilter(event.target.value);
    setPage(1);
  };

  const handleRowsChange = (event) => {
    setRowsPerPage(
      Number(event.target.value),
    );
    setPage(1);
  };

  const handlePrevious = () => {
    setPage((current) =>
      Math.max(1, current - 1),
    );
  };

  const handleNext = () => {
    setPage((current) =>
      Math.min(totalPages, current + 1),
    );
  };

  const handleRefresh = () => {
    refetch();
  };

  /*
   * ------------------------------------------------------------
   * Sticky Account column
   * ------------------------------------------------------------
   */
  const accountStickyHeaderSx = {
    position: "sticky",
    left: 0,
    zIndex: 7,
    minWidth: STICKY_ACCOUNT_WIDTH,
    width: STICKY_ACCOUNT_WIDTH,
    backgroundColor: "#111827 !important",
    boxShadow:
      "2px 0 6px rgba(0, 0, 0, 0.18)",
    whiteSpace: "nowrap",
  };

  const accountStickyBodySx = {
    position: "sticky",
    left: 0,
    zIndex: 4,
    minWidth: STICKY_ACCOUNT_WIDTH,
    width: STICKY_ACCOUNT_WIDTH,
    backgroundColor: "#111827 !important",
    boxShadow:
      "2px 0 6px rgba(0, 0, 0, 0.18)",
    whiteSpace: "nowrap",
    fontWeight: 600,
  };

  /*
   * ------------------------------------------------------------
   * Sticky Symbol column
   * ------------------------------------------------------------
   */
  const symbolStickyHeaderSx = {
    position: "sticky",
    left: STICKY_ACCOUNT_WIDTH,
    zIndex: 7,
    minWidth: STICKY_SYMBOL_WIDTH,
    width: STICKY_SYMBOL_WIDTH,
    backgroundColor: "#111827 !important",
    boxShadow:
      "2px 0 6px rgba(0, 0, 0, 0.10)",
    whiteSpace: "nowrap",
  };

  const symbolStickyBodySx = {
    position: "sticky",
    left: STICKY_ACCOUNT_WIDTH,
    zIndex: 4,
    minWidth: STICKY_SYMBOL_WIDTH,
    width: STICKY_SYMBOL_WIDTH,
    backgroundColor: "#111827 !important",
    boxShadow:
      "2px 0 6px rgba(0, 0, 0, 0.10)",
    whiteSpace: "nowrap",
    fontWeight: 700,
  };

  return (
    <Box
      sx={{
        width: "100%",
        minWidth: 0,
        px: {
          xs: 2,
          md: 3,
        },
        py: 3,
        boxSizing: "border-box",
      }}
    >
      {/* ======================================================
          PAGE HEADER
          ====================================================== */}
      <Stack
        direction={{
          xs: "column",
          sm: "row",
        }}
        justifyContent="space-between"
        alignItems={{
          xs: "flex-start",
          sm: "flex-start",
        }}
        spacing={2}
        sx={{
          mb: 3,
        }}
      >
        <Box>
          <Typography
            variant="h3"
            sx={{
              fontWeight: 800,
              fontSize: {
                xs: "2rem",
                md: "2.25rem",
              },
              lineHeight: 1.2,
            }}
          >
            Single Stock Exposure Condition
          </Typography>

          <Typography
            variant="body1"
            sx={{
              mt: 0.5,
              color: "text.secondary",
            }}
          >
            Client and member-level single
            stock exposure monitoring.
          </Typography>
        </Box>

        <Stack
          direction="row"
          spacing={1}
          sx={{
            flexShrink: 0,
            mt: 0.5,
          }}
        >
          <Button
            variant="outlined"
            startIcon={<DownloadIcon />}
            onClick={exportToCsv}
            disabled={
              isLoading ||
              filteredRecords.length === 0
            }
          >
            Export CSV
          </Button>

          <Button
            variant="outlined"
            startIcon={<RefreshIcon />}
            onClick={handleRefresh}
            disabled={isLoading}
          >
            Refresh
          </Button>
        </Stack>
      </Stack>

      {/* ======================================================
          ERROR
          ====================================================== */}
      {isError && (
        <Alert
          severity="error"
          sx={{
            mb: 3,
            borderRadius: 2,
          }}
        >
          {error?.message ||
            "Failed to load Single Stock Exposure data."}
        </Alert>
      )}

      {/* ======================================================
          SUMMARY CARDS
          ====================================================== */}
      <Box
        sx={{
          display: "grid",
          gridTemplateColumns: {
            xs: "repeat(2, minmax(0, 1fr))",
            sm: "repeat(4, minmax(0, 1fr))",
          },
          gap: 2,
          mb: 3,
        }}
      >
        <Card>
          <CardContent>
            <Typography
              variant="body2"
              color="text.secondary"
            >
              Stocks Checked
            </Typography>

            <Typography
              variant="h4"
              sx={{
                fontWeight: 800,
                mt: 0.5,
              }}
            >
              {summary.symbols ?? 0}
            </Typography>
          </CardContent>
        </Card>

        <Card>
          <CardContent>
            <Typography
              variant="body2"
              color="text.secondary"
            >
              Client Breaches
            </Typography>

            <Typography
              variant="h4"
              sx={{
                fontWeight: 800,
                mt: 0.5,
              }}
            >
              {summary.client_breaches ?? 0}
            </Typography>
          </CardContent>
        </Card>

        <Card>
          <CardContent>
            <Typography
              variant="body2"
              color="text.secondary"
            >
              Member Breaches
            </Typography>

            <Typography
              variant="h4"
              sx={{
                fontWeight: 800,
                mt: 0.5,
              }}
            >
              {summary.member_breaches ?? 0}
            </Typography>
          </CardContent>
        </Card>

        <Card>
          <CardContent>
            <Typography
              variant="body2"
              color="text.secondary"
            >
              Overall Breaches
            </Typography>

            <Typography
              variant="h4"
              sx={{
                fontWeight: 800,
                mt: 0.5,
              }}
            >
              {summary.overall_breaches ?? 0}
            </Typography>
          </CardContent>
        </Card>
      </Box>

      {/* ======================================================
          EXPOSURE CONDITIONS CARD
          ====================================================== */}
      <Card
        sx={{
          width: "100%",
          minWidth: 0,
          overflow: "hidden",
        }}
      >
        <CardContent
          sx={{
            p: 0,
            "&:last-child": {
              pb: 0,
            },
          }}
        >
          {/* --------------------------------------------------
              TABLE HEADER
              -------------------------------------------------- */}
          <Box
            sx={{
              px: 2,
              pt: 2,
              pb: 1.5,
            }}
          >
            <Typography
              variant="h6"
              sx={{
                fontWeight: 700,
              }}
            >
              Exposure Conditions
            </Typography>

            <Typography
              variant="body2"
              color="text.secondary"
              sx={{
                mt: 0.5,
              }}
            >
              Showing {filteredRecords.length}{" "}
              records
            </Typography>
          </Box>

          {/* --------------------------------------------------
              FILTERS
              -------------------------------------------------- */}
          <Box
            sx={{
              px: 2,
              pb: 1.5,
              display: "flex",
              justifyContent: "flex-end",
              alignItems: "center",
              gap: 1.5,
              flexWrap: "wrap",
            }}
          >
            <Typography
              variant="body2"
              color="text.secondary"
            >
              Status
            </Typography>

            <FormControl size="small">
              <Select
                value={statusFilter}
                onChange={handleStatusChange}
                sx={{
                  minWidth: 145,
                }}
              >
                <MenuItem value="All">
                  All
                </MenuItem>

                <MenuItem value="Breach">
                  Breach
                </MenuItem>

                <MenuItem value="Within Limit">
                  Within Limit
                </MenuItem>

                <MenuItem value="Unclassified">
                  Unclassified
                </MenuItem>
              </Select>
            </FormControl>

            <Typography
              variant="body2"
              color="text.secondary"
              sx={{
                ml: {
                  sm: 1,
                },
              }}
            >
              Rows
            </Typography>

            <FormControl size="small">
              <Select
                value={rowsPerPage}
                onChange={handleRowsChange}
                sx={{
                  minWidth: 90,
                }}
              >
                <MenuItem value={10}>
                  10
                </MenuItem>

                <MenuItem value={25}>
                  25
                </MenuItem>

                <MenuItem value={50}>
                  50
                </MenuItem>

                <MenuItem value={100}>
                  100
                </MenuItem>
              </Select>
            </FormControl>
          </Box>

          {/* ==================================================
              TABLE

              IMPORTANT:
              - overflow: auto gives BOTH scrollbars
              - maxHeight creates vertical table scrolling
              - Account + Symbol are sticky
              - Member Status + Overall are NOT sticky
              ================================================== */}
          <TableContainer
            sx={{
              width: "100%",
              maxWidth: "100%",

              /*
               * Vertical scrolling happens inside
               * the table instead of the complete page.
               */
              maxHeight: 560,

              /*
               * Both horizontal and vertical
               * scrolling are enabled.
               */
              overflow: "auto",

              borderTop: "1px solid",
              borderColor: "divider",

              /*
               * Horizontal scrollbar.
               */
              "&::-webkit-scrollbar": {
                width: 12,
                height: 14,
              },

              "&::-webkit-scrollbar-track": {
                backgroundColor: "#0f172a",
              },

              "&::-webkit-scrollbar-thumb": {
                backgroundColor: "#64748b",
                borderRadius: 7,
                border: "3px solid #0f172a",
              },

              "&::-webkit-scrollbar-thumb:hover": {
                backgroundColor: "#94a3b8",
              },

              scrollbarWidth: "auto",
            }}
          >
            <Table
              stickyHeader
              size="small"
              sx={{
                minWidth: 1490,
                tableLayout: "auto",

                "& .MuiTableCell-root": {
                  px: 1.5,
                  py: 1.15,
                  whiteSpace: "nowrap",
                },

                /*
                 * Normal table row hover.
                 */
                "& .MuiTableRow-root:hover td": {
                  backgroundColor: "#1d2636",
                },

                /*
                 * Keep sticky Account/Symbol opaque
                 * while rows move underneath them.
                 */
                "& .sticky-account": {
                  backgroundColor: (theme) =>
                    `${theme.palette.background.paper} !important`,
                },

                "& .sticky-symbol": {
                  backgroundColor: (theme) =>
                    `${theme.palette.background.paper} !important`,
                },

                /*
                 * Sticky columns on hover.
                 */
                "& .MuiTableRow-root:hover .sticky-account":
                  {
                    backgroundColor:
                      "#1d2636 !important",
                  },

                "& .MuiTableRow-root:hover .sticky-symbol":
                  {
                    backgroundColor:
                      "#1d2636 !important",
                  },
              }}
            >
              {/* ==================================================
                  TABLE HEADER
                  ================================================== */}
              <TableHead>
                <TableRow>
                  {/* ----------------------------------------------
                      ACCOUNT - STICKY
                      ---------------------------------------------- */}
                  <TableCell
                    className="sticky-account"
                    sx={accountStickyHeaderSx}
                  >
                    Account
                  </TableCell>

                  {/* ----------------------------------------------
                      SYMBOL - STICKY
                      ---------------------------------------------- */}
                  <TableCell
                    className="sticky-symbol"
                    sx={symbolStickyHeaderSx}
                  >
                    Symbol
                  </TableCell>

                  {/* Category */}
                  <TableCell
                    sx={{
                      minWidth: 120,
                    }}
                  >
                    Category
                  </TableCell>

                  {/* Exposure */}
                  <TableCell
                    align="right"
                    sx={{
                      minWidth: 130,
                    }}
                  >
                    Exposure
                  </TableCell>

                  {/* Client Limit */}
                  <TableCell
                    align="right"
                    sx={{
                      minWidth: 130,
                    }}
                  >
                    Client Limit
                  </TableCell>

                  {/* Client % */}
                  <TableCell
                    align="right"
                    sx={{
                      minWidth: 85,
                    }}
                  >
                    Client %
                  </TableCell>

                  {/* Client Status */}
                  <TableCell
                    sx={{
                      minWidth: 125,
                    }}
                  >
                    Client Status
                  </TableCell>

                  {/* Member Exposure */}
                  <TableCell
                    align="right"
                    sx={{
                      minWidth: 145,
                    }}
                  >
                    Member Exposure
                  </TableCell>

                  {/* Member Limit */}
                  <TableCell
                    align="right"
                    sx={{
                      minWidth: 135,
                    }}
                  >
                    Member Limit
                  </TableCell>

                  {/* Member % */}
                  <TableCell
                    align="right"
                    sx={{
                      minWidth: 90,
                    }}
                  >
                    Member %
                  </TableCell>

                  {/* Member Status - NOT STICKY */}
                  <TableCell
                    sx={{
                      minWidth: 150,
                    }}
                  >
                    Member Status
                  </TableCell>

                  {/* Overall - NOT STICKY */}
                  <TableCell
                    sx={{
                      minWidth: 140,
                    }}
                  >
                    Overall
                  </TableCell>
                </TableRow>
              </TableHead>

              {/* ==================================================
                  TABLE BODY
                  ================================================== */}
              <TableBody>
                {isLoading ? (
                  <TableRow>
                    <TableCell
                      colSpan={12}
                      align="center"
                      sx={{
                        py: 5,
                      }}
                    >
                      Loading exposure records...
                    </TableCell>
                  </TableRow>
                ) : paginatedRecords.length === 0 ? (
                  <TableRow>
                    <TableCell
                      colSpan={12}
                      align="center"
                      sx={{
                        py: 5,
                      }}
                    >
                      No exposure records found.
                    </TableCell>
                  </TableRow>
                ) : (
                  paginatedRecords.map(
                    (row, index) => {
                      const clientStatus =
                        row["Client Status"];

                      const memberStatus =
                        row["Member Status"];

                      const overallStatus =
                        row["Overall Status"];

                      return (
                        <TableRow
                          key={`${row.AccountId}-${row.Symbol}-${index}`}
                          hover
                        >
                          {/* ------------------------------------
                              ACCOUNT - STICKY
                              ------------------------------------ */}
                          <TableCell
                            className="sticky-account"
                            sx={accountStickyBodySx}
                          >
                            {row.AccountId ||
                              EM_DASH}
                          </TableCell>

                          {/* ------------------------------------
                              SYMBOL - STICKY
                              ------------------------------------ */}
                          <TableCell
                            className="sticky-symbol"
                            sx={symbolStickyBodySx}
                          >
                            {row.Symbol ||
                              EM_DASH}
                          </TableCell>

                          {/* Category */}
                          <TableCell
                            sx={{
                              whiteSpace: "nowrap",
                            }}
                          >
                            {row[
                              "Stock Category"
                            ] || EM_DASH}
                          </TableCell>

                          {/* Exposure */}
                          <TableCell
                            align="right"
                            sx={{
                              whiteSpace: "nowrap",
                            }}
                          >
                            {formatCurrency(
                              row.Exposure,
                            )}
                          </TableCell>

                          {/* Client Limit */}
                          <TableCell
                            align="right"
                            sx={{
                              whiteSpace: "nowrap",
                            }}
                          >
                            {formatCurrency(
                              row["Client Limit"],
                            )}
                          </TableCell>

                          {/* Client % */}
                          <TableCell
                            align="right"
                            sx={{
                              whiteSpace: "nowrap",
                            }}
                          >
                            {formatPercent(
                              row[
                                "Client Utilization %"
                              ],
                            )}
                          </TableCell>

                          {/* Client Status */}
                          <TableCell
                            sx={{
                              fontWeight: 700,
                              whiteSpace: "nowrap",
                              color:
                                statusColor(
                                  clientStatus,
                                ),
                            }}
                          >
                            {clientStatus ||
                              EM_DASH}
                          </TableCell>

                          {/* Member Exposure */}
                          <TableCell
                            align="right"
                            sx={{
                              whiteSpace: "nowrap",
                            }}
                          >
                            {formatCurrency(
                              row[
                                "Member Exposure"
                              ],
                            )}
                          </TableCell>

                          {/* Member Limit */}
                          <TableCell
                            align="right"
                            sx={{
                              whiteSpace: "nowrap",
                            }}
                          >
                            {formatCurrency(
                              row["Member Limit"],
                            )}
                          </TableCell>

                          {/* Member % */}
                          <TableCell
                            align="right"
                            sx={{
                              whiteSpace: "nowrap",
                            }}
                          >
                            {formatPercent(
                              row[
                                "Member Utilization %"
                              ],
                            )}
                          </TableCell>

                          {/* ------------------------------------
                              MEMBER STATUS - NOT STICKY
                              ------------------------------------ */}
                          <TableCell
                            sx={{
                              minWidth: 150,
                              fontWeight: 700,
                              whiteSpace: "nowrap",
                              color:
                                statusColor(
                                  memberStatus,
                                ),
                            }}
                          >
                            {memberStatus ||
                              EM_DASH}
                          </TableCell>

                          {/* ------------------------------------
                              OVERALL - NOT STICKY
                              ------------------------------------ */}
                          <TableCell
                            sx={{
                              minWidth: 140,
                              fontWeight: 800,
                              whiteSpace: "nowrap",
                              color:
                                statusColor(
                                  overallStatus,
                                ),
                            }}
                          >
                            {overallStatus ||
                              EM_DASH}
                          </TableCell>
                        </TableRow>
                      );
                    },
                  )
                )}
              </TableBody>
            </Table>
          </TableContainer>

          {/* ====================================================
              PAGINATION
              ==================================================== */}
          <Box
            sx={{
              px: 2,
              py: 1.5,
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 2,
              flexWrap: "wrap",
            }}
          >
            <Typography
              variant="body2"
              color="text.secondary"
            >
              {filteredRecords.length === 0
                ? "0 records"
                : `Showing ${
                    (currentPage - 1) *
                      rowsPerPage +
                    1
                  }\u2013${Math.min(
                    currentPage * rowsPerPage,
                    filteredRecords.length,
                  )} of ${
                    filteredRecords.length
                  } records`}
            </Typography>

            <Stack
              direction="row"
              alignItems="center"
              spacing={1}
            >
              <Button
                variant="outlined"
                size="small"
                onClick={handlePrevious}
                disabled={currentPage <= 1}
              >
                Previous
              </Button>

              <Typography
                variant="body2"
                sx={{
                  minWidth: 90,
                  textAlign: "center",
                  whiteSpace: "nowrap",
                }}
              >
                Page {currentPage} of{" "}
                {totalPages}
              </Typography>

              <Button
                variant="outlined"
                size="small"
                onClick={handleNext}
                disabled={
                  currentPage >= totalPages
                }
              >
                Next
              </Button>
            </Stack>
          </Box>
        </CardContent>
      </Card>
    </Box>
  );
}