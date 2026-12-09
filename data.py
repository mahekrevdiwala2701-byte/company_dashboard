"""Loading, cleaning and sector mapping. No UI code here."""

import pandas as pd
import streamlit as st

# ---------------------------------------------------------------- config
RESULTS_SHEET_ID = "1Q1Siumntv5nBbH8D282S7Bnltl7Ys_PaScFXD_Z__KE"
RESULTS_GID = "1378148789"
# Calculator tab reads this tab instead (Name, codes, Industry, Industry, Igroup, REVENUE Qx FYyy, GP Qx FYyy)
CALC_GID = "1366057729"

MAPPING_SHEET_ID = "1pntnJ9EKu9LaO3NxH1HLldTy-FUKoNTAyP9Bf5zlNio"
MAPPING_GID = "2065898873"

CACHE_SECONDS = 600


LEVELS = ["Sector", "Industry", "Industry Group", "Industry Sub group"]
TEXT_COLS = ["Name", "BSE Code", "NSE Code", "Industry"]   # never converted to numbers

# app level -> exact column name in the "Sector Classification" tab
MAP_COLS = {
    "Sector": "Sector Name",
    "Industry": "Industry New Name",
    "Industry Group": "Igroup Name",             # not "Group": that is the BSE listing group (A, B, X…)
    "Industry Sub group": "Industry Sub group",
}
BASIC_COL = "Industry"                           # used only when "Industry Sub group" is empty
CODE_COLS = ["BSE Codes", "NSE Codes", "Security Code", "Security Id"]
BLANKS = ["", "-", "#N/A", "None", "BSE"]        # "BSE" is what a failed lookup leaves behind
UNMAPPED = "Unclassified"

# When the results sheet uses a different name than the mapping sheet, link them here:
#   "name in results sheet": "same thing's name in the mapping sheet (any level)"
ALIASES = {
    # "IT - Software": "Computers - Software & Consulting",
    # "Finance": "Non Banking Financial Company (NBFC)",
}


# ---------------------------------------------------------------- loaders
def csv_url(sheet_id: str, gid: str) -> str:
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}"



@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def load_results() -> pd.DataFrame:
    return pd.read_csv(
        csv_url(RESULTS_SHEET_ID, RESULTS_GID),
        skiprows=1,
        dtype=str,
        keep_default_na=False
    )



@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def load_calc_results() -> pd.DataFrame:
    """Calculator sheet. The header row is found automatically (the first row that has 'Name')."""
    raw = pd.read_csv(csv_url(RESULTS_SHEET_ID, CALC_GID), header=None, dtype=str, keep_default_na=False)
    head = next((i for i in range(min(10, len(raw)))
                 if raw.iloc[i].astype(str).str.strip().str.lower().eq("name").any()), 0)
    cols, seen = [], {}
    for c in raw.iloc[head].astype(str).str.strip():
        n = seen.get(c, 0)
        cols.append(c if n == 0 else f"{c}.{n}")       # 2nd "Industry" → "Industry.1" (the Sector backup)
        seen[c] = n + 1
    out = raw.iloc[head + 1:].reset_index(drop=True)
    out.columns = cols
    return out


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def load_mapping() -> pd.DataFrame:
    return pd.read_csv(csv_url(MAPPING_SHEET_ID, MAPPING_GID), dtype=str, keep_default_na=False)


def key(s: pd.Series) -> pd.Series:
    """Matching key: lowercase, letters/digits only (ignores spaces, dashes, odd encodings).
    'and' and '&' count as the same, so 'Oil and Gas' matches 'Oil & Gas'."""
    s = s.fillna("").astype(str).str.lower().str.replace("â€“", "-", regex=False)
    s = s.str.replace(r"\band\b", "&", regex=True)
    return s.str.replace(r"[^a-z0-9]", "", regex=True)


def clean_results(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [" ".join(str(c).split()) for c in df.columns]
    df = df.replace({"": pd.NA, "None": pd.NA, "#N/A": pd.NA})
    df = df.dropna(how="all").dropna(axis=1, how="all")

    
    rename = {}

    for c in df.columns:
        if c.strip().lower() in ["industry (bse)", "industry bse"]:
            rename[c] = "Industry"
        else:
            for t in TEXT_COLS:
                if c.strip().lower() == t.lower():
                    rename[c] = t

    df = df.rename(columns=rename)


    for col in df.columns:
        s = df[col].astype("string").str.strip()
        if col in TEXT_COLS:
            if col.endswith("Code"):
                s = s.str.replace(r"\.0$", "", regex=True)
            df[col] = s
            continue
        num = pd.to_numeric(
            s.str.replace("%", "", regex=False).str.replace(",", "", regex=False),
            errors="coerce",
        )
        # "13.01%" means 0.1301 (like Google Sheets), so it matches cells typed as 0.13 in the same column
        num = num.where(~s.str.endswith("%", na=False), num / 100)
        if s.notna().any() and num.notna().sum() >= 0.8 * s.notna().sum():
            df[col] = num

    if "Name" in df.columns:
        df = df[~df["Name"].astype(str).str.contains("Grand Total", case=False, na=False)]
    return df.reset_index(drop=True)


def clean_mapping(m: pd.DataFrame) -> pd.DataFrame:
    """One row per security: the four levels (blank = <NA>) plus its BSE / NSE codes."""
    m = m.copy()
    m.columns = [" ".join(str(c).split()) for c in m.columns]
    lower = {c.lower(): c for c in m.columns}
    missing = [c for c in MAP_COLS.values() if c.lower() not in lower]
    if missing:
        raise ValueError(f"Mapping sheet is missing columns: {missing}")

    def column(name: str) -> pd.Series:
        if name.lower() not in lower:
            return pd.Series(pd.NA, index=m.index, dtype="string")
        s = m[lower[name.lower()]].astype("string").str.strip().str.replace("â€“", "–", regex=False)
        return s.mask(s.isin(BLANKS))

    out = pd.DataFrame({level: column(col) for level, col in MAP_COLS.items()})
    out["_basic"] = column(BASIC_COL)
    for c in CODE_COLS:
        out[c] = column(c).str.upper().str.replace(r"\.0$", "", regex=True)
    return out.reset_index(drop=True)


def level_lookup(tree: pd.DataFrame, level: str) -> pd.DataFrame:
    """name at `level` (as a matching key) -> that level and its parents (most common combination)."""
    cols = LEVELS[: LEVELS.index(level) + 1]
    part = tree.dropna(subset=cols)[cols].copy()
    part["_key"] = key(part[level])
    counts = part.value_counts(["_key"] + cols).reset_index()     # most frequent first
    return counts.drop_duplicates("_key").set_index("_key")[cols]


def fill_from(df: pd.DataFrame, keys: pd.Series, table: pd.DataFrame) -> None:
    """Fill only the EMPTY levels of df, looking each row's key up in `table`."""
    found = table.reindex(keys)
    found.index = df.index
    for c in table.columns:
        df[c] = df[c].fillna(found[c])


def attach_levels(results: pd.DataFrame, mapping: pd.DataFrame) -> pd.DataFrame:
    """Adds Sector / Industry / Industry Group / Industry Sub group to every company.
    1. the company's own row in the mapping sheet (BSE code, then NSE code)
    2. parents of its sub group, taken from other companies
    3. the results sheet's "Industry" text, looked up at every level"""
    df = results.rename(columns={"Industry": "_raw"})
    # the results sheet's own trailing "Industry" / "Igroup" columns: kept only as a last resort
    own = {"Sector": "Industry.1", "Industry Group": "Igroup"}
    backup = {lv: df[c].astype("string").str.strip() for lv, c in own.items() if c in df.columns}
    df = df.drop(columns=[c for c in LEVELS + list(own.values()) if c in df.columns])

    # code -> mapping row; when a code appears twice, the most complete row wins
    best = mapping.assign(_n=mapping[LEVELS].notna().sum(axis=1)).sort_values("_n", ascending=False, kind="stable")
    codes = pd.concat([best[LEVELS + ["_basic"]].assign(_code=best[c]) for c in CODE_COLS])
    codes["_n"] = codes[LEVELS].notna().sum(axis=1)
    codes = (codes.dropna(subset=["_code"]).sort_values("_n", ascending=False, kind="stable")
             .drop_duplicates("_code").set_index("_code"))

    found = pd.DataFrame(pd.NA, index=df.index, columns=LEVELS + ["_basic"], dtype="string")
    for col in ["BSE Code", "NSE Code"]:
        if col in df.columns:
            hit = codes.reindex(df[col].astype("string").str.strip().str.upper().fillna(""))
            hit.index = df.index
            found = found.fillna(hit[found.columns])
    for c in LEVELS:
        df[c] = found[c]
    df["Industry Sub group"] = df["Industry Sub group"].fillna(found["_basic"])

    fill_from(df, key(df["Industry Sub group"]), level_lookup(mapping, "Industry Sub group"))

    alias = (dict(zip(key(pd.Series(list(ALIASES), dtype=str)),
                      key(pd.Series(list(ALIASES.values()), dtype=str)))) if ALIASES else {})
    raw_key = key(df["_raw"]).map(lambda k: alias.get(k, k))
    for level in reversed(LEVELS):                                # Sub group → … → Sector
        fill_from(df, raw_key, level_lookup(mapping, level))

    for level, s in backup.items():
        df[level] = df[level].fillna(s.mask(s.isin(BLANKS)))
    df["Industry Sub group"] = df["Industry Sub group"].fillna(df["_raw"])
    for c in LEVELS:
        df[c] = df[c].fillna(UNMAPPED).astype(str)
    return df


# ---------------------------------------------------------------- the one function the app uses
class DataError(Exception):
    """Raised with a user-friendly message when a sheet can't be used."""


def _build(load) -> tuple[pd.DataFrame, list[str]]:
    try:
        results = clean_results(load())
    except Exception as e:
        raise DataError(f"Couldn't load the results sheet: {e}") from e
    try:
        mapping = clean_mapping(load_mapping())
    except Exception as e:
        raise DataError(f"Couldn't load the sector mapping sheet: {e}") from e
    if "Industry" not in results.columns:
        raise DataError("The results sheet has no 'Industry' column, so companies can't be mapped.")

    df = attach_levels(results, mapping)
    for c in ["Name", "BSE Code", "NSE Code"]:
        if c in df.columns:
            df[c] = df[c].fillna("")

    # lower-case "name nse bse" text, built once, so the company search is instant
    search_cols = [c for c in ["Name", "NSE Code", "BSE Code"] if c in df.columns]
    df["_search"] = df[search_cols].astype(str).agg(" ".join, axis=1).str.lower()

    numeric = [c for c in df.columns
               if not c.startswith("_") and c not in TEXT_COLS + LEVELS
               and pd.api.types.is_numeric_dtype(df[c])]
    return df, numeric

@st.cache_data(ttl=CACHE_SECONDS, show_spinner="Loading data from Google Sheets…")
def get_data() -> tuple[pd.DataFrame, list[str]]:
    """Returns (companies joined with Sector › Industry › Group › Sub group, numeric column names).
    Cached: the sheets are downloaded and processed once every CACHE_SECONDS, not on every click."""
    return _build(load_results)


@st.cache_data(ttl=CACHE_SECONDS, show_spinner="Loading calculator sheet…")
def get_calc_data() -> tuple[pd.DataFrame, list[str]]:
    """Same as get_data, but from the calculator tab (REVENUE / GP per quarter)."""
    return _build(load_calc_results)