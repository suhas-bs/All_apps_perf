"""
core/meta_budget.py
Budget automation logic — Python equivalent of the Apps Script.
"""

from __future__ import annotations

import re
import requests
import urllib3
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Generator

import pandas as pd

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

GRAPH   = "https://graph.facebook.com"
API_VER = "v22.0"

_COL_MAP = {
    "run_flag":    ["run_flag", "run flag", "runflag"],
    "platform":    ["platform"],
    "ad_account":  ["ad_account_id", "ad_account", "account_id"],
    "level":       ["level"],
    "entity_id":   ["entity_id", "entityid"],
    "entity_name": ["entity_name", "entityname", "name"],
    "status":      ["status"],
    "error":       ["error", "error_message"],
}


@dataclass
class BudgetRow:
    index:       int
    run_flag:    str
    platform:    str
    ad_account:  str
    level:       str
    entity_id:   str
    entity_name: str
    budget:      float | None
    date_col:    str
    status:      str = "PENDING"
    error:       str = ""


@dataclass
class RunResult:
    total:    int = 0
    applied:  int = 0
    skipped:  int = 0
    failed:   int = 0
    dry_run:  bool = True
    rows:     list[BudgetRow] = field(default_factory=list)


def _normalise_col(name: str) -> str:
    return str(name).strip().lower().replace(" ", "_")


def _find_col(df_cols: list[str], aliases: list[str]) -> str | None:
    norm = {_normalise_col(c): c for c in df_cols}
    for alias in aliases:
        if alias in norm:
            return norm[alias]
    return None


def _parse_date_header(val) -> date | None:
    if isinstance(val, (datetime, date)):
        return val.date() if isinstance(val, datetime) else val
    s = str(val).strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def load_budget_csv(file_obj) -> tuple[pd.DataFrame, list[str], list[str]]:
    df = pd.read_csv(file_obj, dtype=str)
    df.columns = [str(c).strip() for c in df.columns]
    date_cols = [col for col in df.columns if _parse_date_header(col) is not None]
    return df, date_cols, []


def find_date_column(date_cols: list[str], target: date) -> str | None:
    for col in date_cols:
        if _parse_date_header(col) == target:
            return col
    return None


def extract_rows(
    df: pd.DataFrame,
    date_cols: list[str],
    target_date: date,
) -> tuple[list[BudgetRow], str | None]:
    date_col = find_date_column(date_cols, target_date)
    if date_col is None:
        available = ", ".join(date_cols[:10]) or "none"
        return [], f"Column for {target_date} not found. Available: {available}"

    cols   = list(df.columns)
    get    = lambda aliases: _find_col(cols, aliases)
    c_flag = get(_COL_MAP["run_flag"])
    c_plat = get(_COL_MAP["platform"])
    c_acct = get(_COL_MAP["ad_account"])
    c_lvl  = get(_COL_MAP["level"])
    c_eid  = get(_COL_MAP["entity_id"])
    c_enm  = get(_COL_MAP["entity_name"])

    missing = [k for k, v in {"Run_Flag": c_flag, "Platform": c_plat, "Entity_ID": c_eid}.items() if v is None]
    if missing:
        return [], f"Missing required columns: {', '.join(missing)}"

    rows: list[BudgetRow] = []
    for i, row in df.iterrows():
        raw = str(row.get(date_col, "")).strip()
        try:
            budget = float(raw) if raw else None
        except ValueError:
            budget = None
        rows.append(BudgetRow(
            index       = int(i),
            run_flag    = str(row.get(c_flag, "")).strip().upper(),
            platform    = str(row.get(c_plat, "")).strip().upper() if c_plat else "META",
            ad_account  = str(row.get(c_acct, "")).strip() if c_acct else "",
            level       = str(row.get(c_lvl, "")).strip().upper() if c_lvl else "",
            entity_id   = str(row.get(c_eid, "")).strip(),
            entity_name = str(row.get(c_enm, "")).strip() if c_enm else "",
            budget      = budget,
            date_col    = date_col,
        ))
    return rows, None


def update_meta_budget(entity_id: str, budget_inr: float, token: str, dry_run: bool = True) -> tuple[bool, str]:
    daily_budget_minor = int(round(budget_inr * 100))
    if dry_run:
        return True, f"[DRY RUN] Would set {entity_id} -> Rs.{budget_inr:,.0f} ({daily_budget_minor} minor)"
    url = f"{GRAPH}/{API_VER}/{entity_id}"
    try:
        r = requests.post(url, headers={"Authorization": f"Bearer {token}"},
                          data={"daily_budget": daily_budget_minor}, verify=False, timeout=15)
        d = r.json()
        if r.status_code == 200 and d.get("success"):
            return True, f"Set to Rs.{budget_inr:,.0f}"
        err = d.get("error", {})
        return False, f"{r.status_code}: [{err.get('code','?')}] {err.get('message', r.text)}"
    except Exception as exc:
        return False, f"Request failed: {exc}"


def run_budget_automation(
    rows: list[BudgetRow],
    token: str,
    dry_run: bool = True,
    emergency_stop: bool = False,
) -> Generator[BudgetRow, None, None]:
    for row in rows:
        if emergency_stop:
            row.status = "HOLD"
            row.error  = "Emergency stop activated"
            yield row
            continue
        if row.run_flag not in ("RUN", "YES"):
            row.status = "SKIPPED"
            row.error  = f"Run_Flag={row.run_flag}"
            yield row
            continue
        if row.platform != "META":
            row.status = "SKIPPED"
            row.error  = f"Platform={row.platform}"
            yield row
            continue
        if not row.entity_id or row.entity_id.lower() in ("nan", "none", ""):
            row.status = "SKIPPED"
            row.error  = "No Entity_ID"
            yield row
            continue
        if row.budget is None:
            row.status = "SKIPPED"
            row.error  = "No budget for this date"
            yield row
            continue
        success, msg = update_meta_budget(row.entity_id, row.budget, token, dry_run)
        row.status = "APPLIED" if success else "FAILED"
        row.error  = "" if success else msg
        yield row


def rows_to_df(rows: list[BudgetRow]) -> pd.DataFrame:
    return pd.DataFrame([{
        "Entity_ID":   r.entity_id,
        "Entity_Name": r.entity_name,
        "Level":       r.level,
        "Budget":      f"Rs.{r.budget:,.0f}" if r.budget is not None else "-",
        "Status":      r.status,
        "Error":       r.error,
    } for r in rows])
