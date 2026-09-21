import {
  Download, Refresh, Search, Clear, FilterAlt,
  KeyboardArrowDown, KeyboardArrowUp, FirstPage, LastPage,
  ChevronLeft, ChevronRight, Storage, Groups, ShowChart, Verified, TableView,
} from "@mui/icons-material";
import {
  Alert, Box, Button, Card, Chip, Divider, FormControl, Grid,
  IconButton, InputAdornment, InputLabel, MenuItem, Select, Skeleton,
  Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow,
  TextField, Tooltip, Typography,
} from "@mui/material";
import { useEffect, useMemo, useState } from "react";
import { fetchMTFStockMaster } from "../api/mtfStockMasterApi";

const PAGE_SIZE_OPTIONS = [10, 25, 50, 100];

const COLUMNS = [
  { key:"account_id", label:"AccountId", width:130, type:"text", sticky:true, left:0 },
  { key:"symbol", label:"SYMBOL", width:125, type:"text", sticky:true, left:130 },
  { key:"series", label:"SERIES", width:80, type:"text" },
  { key:"isin", label:"ISIN", width:160, type:"text" },
  { key:"scripcode", label:"SCRIPCODE", width:120, type:"text" },
  { key:"var", label:"VAR", width:90, type:"number" },
  { key:"elm", label:"ELM", width:90, type:"number" },
  { key:"adhoc", label:"ADHOC", width:95, type:"number" },
  { key:"mtf_var", label:"MTF VAR", width:105, type:"number" },
  { key:"market_cap", label:"MARKET CAP", width:135, type:"number" },
  { key:"turnover", label:"TURNOVER", width:110, type:"number" },
  { key:"nse_fo", label:"NSE F&O", width:90, type:"boolean" },
  { key:"market_cap_category", label:"MARKET CAP CATEGORY", width:165, type:"category" },
  { key:"sur_indicator", label:"SUR INDICATOR", width:140, type:"surveillance" },
  { key:"company_name", label:"COMPANY NAME", width:250, type:"text" },
  { key:"exchange", label:"EXCHANGE", width:105, type:"text" },
  { key:"exchange_close_price", label:"CLOSE PRICE", width:115, type:"number" },
  { key:"exchange_trading_date", label:"TRADING DATE", width:125, type:"text" },
  { key:"exchange_data_status", label:"DATA STATUS", width:125, type:"status" },
];

function cleanValue(value) {
  if (value == null || String(value).trim() === "") return "—";
  const v = String(value).trim().toLowerCase();
  return ["nan","none","null","undefined"].includes(v) ? "—" : String(value).trim();
}

function formatNumber(value) {
  if (cleanValue(value) === "—") return "—";
  const number = Number(String(value).replace(/,/g, ""));
  return Number.isFinite(number)
    ? new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 }).format(number)
    : cleanValue(value);
}

function formatCompactNumber(value) {
  if (value == null || value === "") return "—";
  const n = Number(String(value).replace(/,/g, ""));
  if (!Number.isFinite(n)) return cleanValue(value);
  if (Math.abs(n) >= 1e12) return `${(n / 1e12).toFixed(2)}T`;
  if (Math.abs(n) >= 1e9) return `${(n / 1e9).toFixed(2)}B`;
  if (Math.abs(n) >= 1e6) return `${(n / 1e6).toFixed(2)}M`;
  if (Math.abs(n) >= 1e3) return `${(n / 1e3).toFixed(2)}K`;
  return formatNumber(n);
}

function renderBoolean(value) {
  const v = String(value ?? "").trim().toUpperCase();
  if (v === "YES" || v === "Y") {
    return (
      <Chip
        label="YES"
        size="small"
        sx={{
          minWidth:48,
          fontWeight:800,
          color:"success.main",
          backgroundColor:"rgba(34,197,94,.12)",
          border:"1px solid rgba(34,197,94,.25)",
        }}
      />
    );
  }
  if (v === "NO" || v === "N") {
    return (
      <Chip
        label="NO"
        size="small"
        sx={{
          minWidth:42,
          fontWeight:700,
          color:"text.secondary",
          backgroundColor:"rgba(148,163,184,.12)",
          border:"1px solid rgba(148,163,184,.18)",
        }}
      />
    );
  }
  return "—";
}

function renderStatus(value) {
  const status = cleanValue(value);
  if (status === "—") return status;

  const normalized = status.toUpperCase();

  if (normalized === "FULL") {
    return <Chip label="FULL" size="small" color="success" variant="outlined" sx={{ fontWeight:800 }} />;
  }

  if (normalized === "PARTIAL") {
    return <Chip label="PARTIAL" size="small" color="warning" variant="outlined" sx={{ fontWeight:800 }} />;
  }

  if (normalized === "UNRESOLVED") {
    return <Chip label="UNRESOLVED" size="small" color="error" variant="outlined" sx={{ fontWeight:800 }} />;
  }

  return <Chip label={status} size="small" variant="outlined" sx={{ fontWeight:700 }} />;
}

function renderCategory(value) {
  const category = cleanValue(value);
  if (category === "—") return category;
  let color = "default";
  if (category.toLowerCase().includes("large")) color = "primary";
  else if (category.toLowerCase().includes("mid")) color = "success";
  else if (category.toLowerCase().includes("small")) color = "warning";
  return <Chip label={category} size="small" color={color} variant="outlined" sx={{ fontWeight:700 }} />;
}

function renderSurveillance(value) {
  const indicator = cleanValue(value);
  if (indicator === "—") return indicator;
  return <Chip label={indicator} size="small" sx={{ fontWeight:700, color:"warning.dark", backgroundColor:"rgba(245,158,11,.14)", border:"1px solid rgba(245,158,11,.35)" }} />;
}

function renderCell(column, value) {
  if (column.type === "number") return formatNumber(value);
  if (column.type === "boolean") return renderBoolean(value);
  if (column.type === "category") return renderCategory(value);
  if (column.type === "surveillance") return renderSurveillance(value);
  if (column.type === "status") return renderStatus(value);
  return cleanValue(value);
}

function compareValues(a, b, type, direction) {
  let result;
  if (type === "number") {
    const na = Number(String(a ?? "").replace(/,/g, ""));
    const nb = Number(String(b ?? "").replace(/,/g, ""));
    result = Number.isFinite(na) && Number.isFinite(nb)
      ? na - nb
      : String(a ?? "").localeCompare(String(b ?? ""), undefined, { numeric:true, sensitivity:"base" });
  } else {
    result = String(a ?? "").localeCompare(String(b ?? ""), undefined, { numeric:true, sensitivity:"base" });
  }
  return direction === "asc" ? result : -result;
}

function downloadCsv(rows) {
  if (!rows.length) return;
  const escapeCsv = (value) => `"${String(value ?? "").replace(/"/g, '""')}"`;
  const output = [
    COLUMNS.map(c => escapeCsv(c.label)).join(","),
    ...rows.map(row => COLUMNS.map(c => escapeCsv(row[c.key])).join(",")),
  ].join("\n");
  const blob = new Blob([output], { type:"text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "MTF_Stock_Master.csv";
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

function SummaryCard({ icon, label, value, helper }) {
  return (
    <Card elevation={0} sx={{ height:"100%", border:"1px solid", borderColor:"divider", borderRadius:2.5 }}>
      <Stack direction="row" spacing={1.5} alignItems="center" sx={{ p:2 }}>
        <Box sx={{ width:42, height:42, borderRadius:2, display:"grid", placeItems:"center", backgroundColor:"action.hover", color:"primary.main" }}>{icon}</Box>
        <Box minWidth={0}>
          <Typography variant="caption" color="text.secondary" fontWeight={700} sx={{ textTransform:"uppercase", letterSpacing:.5 }}>{label}</Typography>
          <Typography variant="h6" fontWeight={800} noWrap>{value}</Typography>
          <Typography variant="caption" color="text.secondary" noWrap>{helper}</Typography>
        </Box>
      </Stack>
    </Card>
  );
}

function LoadingTable() {
  return (
    <TableContainer sx={{ maxHeight:650 }}>
      <Table stickyHeader size="small">
        <TableHead><TableRow>{COLUMNS.map(c => <TableCell key={c.key} sx={{ minWidth:c.width }}><Skeleton width="75%" /></TableCell>)}</TableRow></TableHead>
        <TableBody>{Array.from({length:10}).map((_,i) => <TableRow key={i}>{COLUMNS.map(c => <TableCell key={c.key}><Skeleton /></TableCell>)}</TableRow>)}</TableBody>
      </Table>
    </TableContainer>
  );
}

export default function MTFStockMasterPage() {
  const [rows,setRows] = useState([]);
  const [loading,setLoading] = useState(true);
  const [error,setError] = useState("");
  const [search,setSearch] = useState("");
  const [accountFilter,setAccountFilter] = useState("ALL");
  const [categoryFilter,setCategoryFilter] = useState("ALL");
  const [nseFoFilter,setNseFoFilter] = useState("ALL");
  const [surveillanceFilter,setSurveillanceFilter] = useState("ALL");
  const [sortKey,setSortKey] = useState("symbol");
  const [sortDirection,setSortDirection] = useState("asc");
  const [page,setPage] = useState(0);
  const [pageSize,setPageSize] = useState(25);

  async function loadData() {
  setLoading(true);
  setError("");

  try {
    const token =
      window.localStorage.getItem("fus_access_token");

    if (!token) {
      setRows([]);
      setError(
        "Your login session is unavailable. Please log in again.",
      );
      return;
    }

    const data =
      await fetchMTFStockMaster(token);

    setRows(
      Array.isArray(data) ? data : [],
    );

    setPage(0);
  } catch (loadError) {
    setRows([]);

    setError(
      loadError?.message ||
        "Failed to load MTF Stock Master.",
    );
  } finally {
    setLoading(false);
  }
}

  useEffect(() => {
  loadData();
}, []);

  const uniqueClients = useMemo(() => new Set(rows.map(r => String(r.account_id ?? "").trim()).filter(Boolean)).size, [rows]);
  const uniqueSymbols = useMemo(() => new Set(rows.map(r => String(r.symbol ?? "").trim().toUpperCase()).filter(Boolean)).size, [rows]);
  const nseFoCount = useMemo(
    () => rows.filter(r => {
      const value = String(r.nse_fo ?? "").trim().toUpperCase();
      return value === "YES" || value === "Y";
    }).length,
    [rows],
  );
  const enrichedCount = useMemo(() => rows.filter(r => r.market_cap != null && String(r.market_cap).trim() !== "").length, [rows]);

  const accounts = useMemo(() => [...new Set(rows.map(r => String(r.account_id ?? "").trim()).filter(Boolean))].sort(), [rows]);
  const categories = useMemo(() => [...new Set(rows.map(r => String(r.market_cap_category ?? "").trim()).filter(Boolean))].sort(), [rows]);
  const surveillanceValues = useMemo(() => [...new Set(rows.map(r => String(r.sur_indicator ?? "").trim()).filter(Boolean))].sort(), [rows]);

  const filteredRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rows.filter(row => {
      if (accountFilter !== "ALL" && String(row.account_id ?? "") !== accountFilter) return false;
      if (categoryFilter !== "ALL" && String(row.market_cap_category ?? "") !== categoryFilter) return false;
      if (nseFoFilter !== "ALL" && String(row.nse_fo ?? "").toUpperCase() !== nseFoFilter) return false;
      if (surveillanceFilter !== "ALL" && String(row.sur_indicator ?? "") !== surveillanceFilter) return false;
      if (!q) return true;
      return COLUMNS.some(c => String(row[c.key] ?? "").toLowerCase().includes(q));
    });
  }, [rows,search,accountFilter,categoryFilter,nseFoFilter,surveillanceFilter]);

  const sortedRows = useMemo(() => {
    const column = COLUMNS.find(c => c.key === sortKey) || COLUMNS[1];
    return [...filteredRows].sort((a,b) => compareValues(a[column.key], b[column.key], column.type, sortDirection));
  }, [filteredRows,sortKey,sortDirection]);

  const totalPages = Math.max(1, Math.ceil(sortedRows.length / pageSize));
  const safePage = Math.min(page, totalPages - 1);
  const paginatedRows = sortedRows.slice(safePage * pageSize, (safePage + 1) * pageSize);
  const firstRow = sortedRows.length ? safePage * pageSize + 1 : 0;
  const lastRow = Math.min((safePage + 1) * pageSize, sortedRows.length);

  const hasFilters = Boolean(search.trim()) || accountFilter !== "ALL" || categoryFilter !== "ALL" ||
    nseFoFilter !== "ALL" || surveillanceFilter !== "ALL";

  function handleSort(column) {
    if (sortKey === column.key) setSortDirection(d => d === "asc" ? "desc" : "asc");
    else { setSortKey(column.key); setSortDirection("asc"); }
    setPage(0);
  }

  function clearFilters() {
    setSearch(""); setAccountFilter("ALL"); setCategoryFilter("ALL");
    setNseFoFilter("ALL"); setSurveillanceFilter("ALL"); setPage(0);
  }

  const filterSelect = (label,value,onChange,items) => (
    <FormControl fullWidth size="small">
      <InputLabel>{label}</InputLabel>
      <Select value={value} label={label} onChange={e => { onChange(e.target.value); setPage(0); }}>
        {items.map(item => <MenuItem key={item.value} value={item.value}>{item.label}</MenuItem>)}
      </Select>
    </FormControl>
  );

  return (
    <Box sx={{ pb:4 }}>
      <Stack direction={{xs:"column",lg:"row"}} justifyContent="space-between" alignItems={{xs:"flex-start",lg:"center"}} spacing={2} mb={2.5}>
        <Box>
          <Stack direction="row" spacing={1} alignItems="center" mb={.5}>
            <TableView color="primary" />
            <Typography variant="h4" fontWeight={850}>MTF Stock Master</Typography>
          </Stack>
          <Typography color="text.secondary">Account-wise enriched stock master from the active MTF, exchange and daily NFO data.</Typography>
          {!loading && <Stack direction="row" spacing={1} mt={1.25} flexWrap="wrap">
            <Chip size="small" label={`${rows.length.toLocaleString("en-IN")} positions`} variant="outlined" />
            <Chip size="small" label={`${uniqueClients.toLocaleString("en-IN")} clients`} variant="outlined" />
            <Chip size="small" label={`${uniqueSymbols.toLocaleString("en-IN")} symbols`} variant="outlined" />
          </Stack>}
        </Box>
        <Stack direction="row" spacing={1}>
          <Button variant="outlined" startIcon={<Refresh />} onClick={loadData} disabled={loading}>Refresh</Button>
          <Button variant="contained" startIcon={<Download />} onClick={() => downloadCsv(sortedRows)} disabled={!sortedRows.length || loading}>Export CSV</Button>
        </Stack>
      </Stack>

      {error && <Alert severity="error" sx={{ mb:2 }} action={<Button color="inherit" size="small" onClick={loadData}>Retry</Button>}>{error}</Alert>}

      <Grid container spacing={1.5} mb={2.5}>
        <Grid size={{xs:12,sm:6,md:3}}><SummaryCard icon={<Storage />} label="Total Positions" value={loading ? "—" : rows.length.toLocaleString("en-IN")} helper="Active MTF upload" /></Grid>
        <Grid size={{xs:12,sm:6,md:3}}><SummaryCard icon={<Groups />} label="Unique Clients" value={loading ? "—" : uniqueClients.toLocaleString("en-IN")} helper="Distinct AccountId" /></Grid>
        <Grid size={{xs:12,sm:6,md:3}}><SummaryCard icon={<ShowChart />} label="Unique Symbols" value={loading ? "—" : uniqueSymbols.toLocaleString("en-IN")} helper={`${enrichedCount.toLocaleString("en-IN")} enriched with market cap`} /></Grid>
        <Grid size={{xs:12,sm:6,md:3}}><SummaryCard icon={<Verified />} label="NSE F&O" value={loading ? "—" : nseFoCount.toLocaleString("en-IN")} helper="Positions available in daily NFO file" /></Grid>
      </Grid>

      <Card elevation={0} sx={{ mb:2, border:"1px solid", borderColor:"divider", borderRadius:2.5 }}>
        <Box sx={{p:2}}>
          <Stack direction={{xs:"column",md:"row"}} alignItems={{xs:"flex-start",md:"center"}} justifyContent="space-between" spacing={1.5} mb={1.5}>
            <Stack direction="row" spacing={1} alignItems="center"><FilterAlt fontSize="small" color="primary" /><Typography fontWeight={800}>Filters</Typography>{hasFilters && <Chip size="small" color="primary" label="Active" />}</Stack>
            <Button size="small" startIcon={<Clear />} onClick={clearFilters} disabled={!hasFilters}>Clear Filters</Button>
          </Stack>

          <Grid container spacing={1.5}>
            <Grid size={{xs:12,md:4}}>
              <TextField fullWidth size="small" label="Search" placeholder="Account, symbol, ISIN, company..." value={search}
                onChange={e => {setSearch(e.target.value);setPage(0);}}
                slotProps={{input:{startAdornment:<InputAdornment position="start"><Search fontSize="small" /></InputAdornment>,
                  endAdornment:search?<InputAdornment position="end"><IconButton size="small" onClick={()=>{setSearch("");setPage(0);}}><Clear fontSize="small" /></IconButton></InputAdornment>:null}}} />
            </Grid>
            <Grid size={{xs:6,md:2}}>{filterSelect("Account",accountFilter,setAccountFilter,[{value:"ALL",label:"All Accounts"},...accounts.map(x=>({value:x,label:x}))])}</Grid>
            <Grid size={{xs:6,md:2}}>{filterSelect("Market Cap",categoryFilter,setCategoryFilter,[{value:"ALL",label:"All Categories"},...categories.map(x=>({value:x,label:x}))])}</Grid>
            <Grid size={{xs:4,md:1.25}}>{filterSelect("NSE FO",nseFoFilter,setNseFoFilter,[{value:"ALL",label:"All"},{value:"YES",label:"Yes"},{value:"NO",label:"No"}])}</Grid>
            <Grid size={{xs:4,md:1}}>{filterSelect("SUR",surveillanceFilter,setSurveillanceFilter,[{value:"ALL",label:"All"},...surveillanceValues.map(x=>({value:x,label:x}))])}</Grid>
          </Grid>
        </Box>
      </Card>

      <Card elevation={0} sx={{ border:"1px solid", borderColor:"divider", borderRadius:2.5, overflow:"hidden" }}>
        <Box sx={{px:2,py:1.25,backgroundColor:"action.hover",borderBottom:"1px solid",borderColor:"divider"}}>
          <Stack direction={{xs:"column",sm:"row"}} justifyContent="space-between" alignItems={{xs:"flex-start",sm:"center"}} spacing={1}>
            <Box>
              <Typography fontWeight={800}>Stock Master Records</Typography>
              <Typography variant="caption" color="text.secondary">
                {loading ? "Loading active MTF dataset..." : hasFilters ? `Showing ${sortedRows.length.toLocaleString("en-IN")} matching records` : `Showing all ${rows.length.toLocaleString("en-IN")} records`}
              </Typography>
            </Box>
            <Stack direction="row" spacing={1} alignItems="center">
              <Typography variant="caption" color="text.secondary">Rows per page</Typography>
              <FormControl size="small" sx={{minWidth:82}}>
                <Select value={pageSize} onChange={e=>{setPageSize(Number(e.target.value));setPage(0);}} sx={{height:34}}>
                  {PAGE_SIZE_OPTIONS.map(size=><MenuItem key={size} value={size}>{size}</MenuItem>)}
                </Select>
              </FormControl>
            </Stack>
          </Stack>
        </Box>

        {loading ? <LoadingTable /> : <>
          <TableContainer sx={{maxHeight:650,overflow:"auto"}}>
            <Table stickyHeader size="small" sx={{minWidth:COLUMNS.reduce((n,c)=>n+c.width,0)}}>
              <TableHead><TableRow>
                {COLUMNS.map(column => {
                  const active = sortKey === column.key;
                  return <TableCell key={column.key} sx={{minWidth:column.width,width:column.width,fontWeight:800,fontSize:11,letterSpacing:.4,whiteSpace:"nowrap",backgroundColor:"background.paper",...(column.sticky?{position:"sticky",left:column.left,zIndex:5}:{})}}>
                    <Button variant="text" color="inherit" onClick={()=>handleSort(column)} sx={{minWidth:0,px:0,py:.5,fontWeight:800,fontSize:11,textTransform:"uppercase",justifyContent:"flex-start"}} endIcon={active ? (sortDirection==="asc"?<KeyboardArrowUp fontSize="small" />:<KeyboardArrowDown fontSize="small" />) : null}>{column.label}</Button>
                  </TableCell>;
                })}
              </TableRow></TableHead>
              <TableBody>
                {paginatedRows.length === 0 ? <TableRow><TableCell colSpan={COLUMNS.length} sx={{py:8,textAlign:"center"}}>
                  <Stack alignItems="center" spacing={1}><Search color="disabled" sx={{fontSize:42}} /><Typography fontWeight={700}>No records found</Typography><Typography variant="body2" color="text.secondary">Try changing your search or filters.</Typography>{hasFilters&&<Button size="small" startIcon={<Clear />} onClick={clearFilters}>Clear Filters</Button>}</Stack>
                </TableCell></TableRow> :
                paginatedRows.map((row,i)=><TableRow key={`${row.account_id}-${row.symbol}-${safePage}-${i}`} hover>
                  {COLUMNS.map(column=><TableCell key={column.key} sx={{minWidth:column.width,maxWidth:column.width,whiteSpace:"nowrap",overflow:"hidden",textOverflow:"ellipsis",fontSize:12.5,...(column.type==="number"?{textAlign:"right"}:{}),...(column.sticky?{position:"sticky",left:column.left,zIndex:2,backgroundColor:"background.paper"}:{}),...(column.key==="symbol"?{fontWeight:800}:{})}}>
                    {column.key==="market_cap" ? <Tooltip title={formatNumber(row[column.key])}><span>{formatCompactNumber(row[column.key])}</span></Tooltip> : renderCell(column,row[column.key])}
                  </TableCell>)}
                </TableRow>)}
              </TableBody>
            </Table>
          </TableContainer>
          <Divider />
          <Box sx={{px:2,py:1.25}}>
            <Stack direction={{xs:"column",sm:"row"}} justifyContent="space-between" alignItems={{xs:"flex-start",sm:"center"}} spacing={1}>
              <Typography variant="body2" color="text.secondary">{sortedRows.length===0?"No records":`${firstRow.toLocaleString("en-IN")}–${lastRow.toLocaleString("en-IN")} of ${sortedRows.length.toLocaleString("en-IN")}`}</Typography>
              <Stack direction="row" spacing={.5} alignItems="center">
                <Typography variant="body2" color="text.secondary" mr={1}>Page {safePage+1} of {totalPages}</Typography>
                <IconButton size="small" onClick={()=>setPage(0)} disabled={safePage===0}><FirstPage fontSize="small" /></IconButton>
                <IconButton size="small" onClick={()=>setPage(p=>Math.max(0,p-1))} disabled={safePage===0}><ChevronLeft fontSize="small" /></IconButton>
                <Chip size="small" label={safePage+1} color="primary" variant="outlined" sx={{minWidth:42,fontWeight:800}} />
                <IconButton size="small" onClick={()=>setPage(p=>Math.min(totalPages-1,p+1))} disabled={safePage>=totalPages-1}><ChevronRight fontSize="small" /></IconButton>
                <IconButton size="small" onClick={()=>setPage(totalPages-1)} disabled={safePage>=totalPages-1}><LastPage fontSize="small" /></IconButton>
              </Stack>
            </Stack>
          </Box>
        </>}
      </Card>
    </Box>
  );
}
