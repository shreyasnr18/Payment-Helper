#!/usr/bin/env python3
"""Payment Helper — Desktop Accounting & Recovery Console.

Zero external dependencies (Python 3.10+ standard library).
Launch from Command Prompt:
    python recovery_model_app.py
"""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
import webbrowser

DEFAULT_CLOUD_URL = "https://ehya23cown5bbzkrzwel5y5ut40jfxqg.lambda-url.us-east-1.on.aws"
CLOUD_URL = os.environ.get("PAYMENT_HELPER_URL", DEFAULT_CLOUD_URL).rstrip("/")

DESKTOP_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Payment Helper — Accounting &amp; Recovery Workbench</title>
<style>
  :root {
    --header-bg: #13293d;
    --fkey-bg: #1b3650;
    --fkey-active: #ffffff;
    --bg: #f3f5f8;
    --paper: #ffffff;
    --ink: #151922;
    --ink-soft: #3a4252;
    --muted: #667085;
    --line: #d8dee8;
    --line-dark: #bcc5d4;
    --accent: #175cd3;
    --accent-bg: #eff4ff;
    --green: #0f764a;
    --green-bg: #e7f6ee;
    --amber: #935308;
    --amber-bg: #fef4e6;
    --red: #b92b2b;
    --red-bg: #fdecec;
    --sans: "Segoe UI", "Inter", -apple-system, sans-serif;
    --mono: Consolas, "IBM Plex Mono", monospace;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: var(--sans);
    font-size: 13.5px;
    color: var(--ink);
    background: var(--bg);
    height: 100vh;
    display: flex;
    flex-direction: column;
    overflow: hidden;
    -webkit-font-smoothing: antialiased;
  }
  .mono { font-family: var(--mono); }

  /* Familiar Accounting Top Strip (Company + Period + Status) */
  .top-ledger-bar {
    height: 46px;
    background: var(--header-bg);
    color: #f1f5f9;
    padding: 0 18px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    border-bottom: 1px solid #0c1b29;
    flex-shrink: 0;
  }
  .top-left { display: flex; align-items: center; gap: 16px; }
  .app-name { font-weight: 700; font-size: 14.5px; letter-spacing: -0.2px; color: #ffffff; }
  .top-divider { color: #486581; }
  .company-label { font-size: 13px; color: #cbd5e1; font-weight: 600; }
  .top-right { display: flex; align-items: center; gap: 14px; font-size: 12.5px; }
  .period-tag { color: #cbd5e1; font-family: var(--mono); font-size: 12px; }
  .conn-indicator {
    display: inline-flex; align-items: center; gap: 6px;
    background: rgba(255,255,255,0.1); padding: 4px 10px; border-radius: 4px; font-weight: 600; font-size: 12px;
  }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: #fbbf24; }
  .dot.ok { background: #34d399; }

  /* Main Body + Familiar Function-Key Sidebar (Like Tally Prime Right/Left Rail) */
  .shell {
    flex: 1;
    display: flex;
    overflow: hidden;
  }
  .fkey-rail {
    width: 224px;
    background: var(--fkey-bg);
    color: #e2e8f0;
    padding: 10px 8px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    flex-shrink: 0;
    border-right: 1px solid #102336;
  }
  .fkey-list { display: grid; gap: 4px; }
  .fkey-btn {
    width: 100%;
    border: 1px solid rgba(255,255,255,0.08);
    background: rgba(255,255,255,0.04);
    color: #e2e8f0;
    padding: 9px 10px;
    border-radius: 5px;
    cursor: pointer;
    text-align: left;
    font-family: var(--sans);
    font-size: 13px;
    display: flex;
    align-items: center;
    gap: 9px;
    transition: background-color 120ms ease;
  }
  .fkey-btn:hover { background: rgba(255,255,255,0.12); color: #ffffff; }
  .fkey-btn.active {
    background: var(--fkey-active);
    color: var(--header-bg);
    font-weight: 700;
    border-color: #ffffff;
  }
  .fkey-tag {
    font-family: var(--mono);
    font-size: 11px;
    font-weight: 700;
    padding: 2px 5px;
    border-radius: 3px;
    background: rgba(0,0,0,0.24);
    color: #93c5fd;
    min-width: 30px;
    text-align: center;
  }
  .fkey-btn.active .fkey-tag {
    background: var(--header-bg);
    color: #ffffff;
  }
  .rail-hint {
    font-size: 11.5px;
    color: #9fb3c8;
    padding: 8px 6px 2px;
    border-top: 1px solid rgba(255,255,255,0.1);
    line-height: 1.45;
  }

  /* Main Accounting Register Area */
  .main-stage {
    flex: 1;
    overflow-y: auto;
    padding: 20px 24px 44px;
  }
  .stage-wrap { max-width: 1060px; margin: 0 auto; }

  .screen { display: none; }
  .screen.active { display: block; }

  .screen-banner {
    background: var(--paper);
    border: 1px solid var(--line);
    border-left: 4px solid var(--header-bg);
    padding: 13px 18px;
    margin-bottom: 16px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
  }
  .screen-banner h2 { margin: 0; font-size: 16px; font-weight: 700; color: var(--header-bg); }
  .screen-banner p { margin: 2px 0 0; font-size: 12.5px; color: var(--muted); }

  .setup-strip {
    background: var(--amber-bg);
    border: 1px solid #f2cb96;
    color: var(--amber);
    padding: 11px 16px;
    border-radius: 5px;
    margin-bottom: 16px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
  }

  .summary-row {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 12px;
    margin-bottom: 16px;
  }
  .sum-box {
    background: var(--paper);
    border: 1px solid var(--line);
    padding: 13px 15px;
    border-radius: 5px;
  }
  .sum-lbl { font-size: 11.5px; color: var(--muted); font-weight: 600; text-transform: uppercase; letter-spacing: 0.03em; }
  .sum-val { font-size: 21px; font-weight: 700; margin-top: 4px; font-family: var(--mono); }

  .sheet {
    background: var(--paper);
    border: 1px solid var(--line);
    border-radius: 5px;
    margin-bottom: 16px;
    overflow: hidden;
  }
  .sheet-head {
    background: #f8fafc;
    padding: 11px 16px;
    border-bottom: 1px solid var(--line);
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }
  .sheet-head h3 { margin: 0; font-size: 13.5px; font-weight: 700; color: var(--ink); }
  .sheet-body { padding: 16px; }

  .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
  .grid-3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; }

  /* Clean Inputs & Buttons */
  label.lbl { display: block; font-size: 12px; font-weight: 600; color: var(--ink-soft); margin-bottom: 4px; }
  input[type=text], input[type=password], input[type=number], input[type=date], select {
    width: 100%;
    padding: 7px 10px;
    border: 1px solid var(--line-dark);
    border-radius: 4px;
    font-family: var(--sans);
    font-size: 13px;
    background: #ffffff;
    color: var(--ink);
    outline: none;
  }
  input:focus, select:focus { border-color: var(--accent); }

  .btn {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 7px 13px;
    border-radius: 4px;
    border: 1px solid var(--line-dark);
    background: #ffffff;
    color: var(--ink);
    font-family: var(--sans);
    font-size: 12.5px;
    font-weight: 600;
    cursor: pointer;
    white-space: nowrap;
  }
  .btn:hover { background: #f1f5f9; border-color: #94a3b8; }
  .btn-primary { background: var(--header-bg); color: #ffffff; border-color: var(--header-bg); }
  .btn-primary:hover { background: #1e3f5c; }
  .btn-accent { background: var(--accent); color: #ffffff; border-color: var(--accent); }
  .btn-accent:hover { background: #1249ad; }
  .btn-red { background: #fff; color: var(--red); border-color: #f1b9b9; }
  .btn-red:hover { background: var(--red-bg); }

  /* Ledger Tables */
  table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
  th {
    text-align: left;
    padding: 8px 12px;
    background: #eef2f6;
    border-bottom: 1px solid var(--line-dark);
    font-size: 11.5px;
    font-weight: 700;
    color: var(--ink-soft);
  }
  td { padding: 9px 12px; border-bottom: 1px solid var(--line); vertical-align: middle; }
  tbody tr:hover { background: #f9fbfd; }
  .num { text-align: right; font-family: var(--mono); }

  .status-tag { display: inline-block; padding: 2px 8px; border-radius: 3px; font-size: 11px; font-weight: 700; }
  .st-ok { background: var(--green-bg); color: var(--green); }
  .st-warn { background: var(--amber-bg); color: var(--amber); }
  .st-bad { background: var(--red-bg); color: var(--red); }
  .st-info { background: var(--accent-bg); color: var(--accent); }

  /* Stepper Cards for Auto-Pilot */
  .step-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-bottom: 16px; }
  .step-box {
    border: 1px solid var(--line);
    background: #fafbfc;
    padding: 12px;
    border-radius: 5px;
  }
  .step-box.done { border-color: #9ad8bc; background: var(--green-bg); }
  .step-box.failed { border-color: #f1b5b5; background: var(--red-bg); }

  /* Clean Feature Switches (F11) */
  .feat-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 12px 0;
    border-bottom: 1px solid var(--line);
  }
  .feat-row:last-child { border-bottom: 0; }
  .yn-select { width: 90px !important; font-weight: 700; text-align: center; }
</style>
</head>
<body>
  <!-- Familiar Top Accounting Header -->
  <header class="top-ledger-bar">
    <div class="top-left">
      <span class="app-name">Payment Helper</span>
      <span class="top-divider">|</span>
      <span class="company-label" id="top-company">No Institution Selected</span>
    </div>
    <div class="top-right">
      <span class="period-tag">FY 2026-27</span>
      <span class="conn-indicator">
        <span class="dot" id="top-dot"></span>
        <span id="top-conn-txt">Setup Required (F12)</span>
      </span>
    </div>
  </header>

  <div class="shell">
    <!-- Function-Key Navigation Rail (Works by Click OR Keyboard F2..F12) -->
    <aside class="fkey-rail">
      <div class="fkey-list">
        <button class="fkey-btn active" id="nav-daybook" onclick="goScreen('daybook')">
          <span class="fkey-tag">F2</span><span>Day Book</span>
        </button>
        <button class="fkey-btn" id="nav-brs" onclick="goScreen('brs')">
          <span class="fkey-tag">F4</span><span>Bank Reconciliation</span>
        </button>
        <button class="fkey-btn" id="nav-students" onclick="goScreen('students')">
          <span class="fkey-tag">F5</span><span>Student Fee Register</span>
        </button>
        <button class="fkey-btn" id="nav-autopilot" onclick="goScreen('autopilot')">
          <span class="fkey-tag">F6</span><span>Auto-Pilot Close</span>
        </button>
        <button class="fkey-btn" id="nav-exceptions" onclick="goScreen('exceptions')">
          <span class="fkey-tag">F8</span><span>Refunds &amp; Holds</span>
        </button>
        <button class="fkey-btn" id="nav-features" onclick="goScreen('features')">
          <span class="fkey-tag">F11</span><span>Features &amp; Assistant</span>
        </button>
        <button class="fkey-btn" id="nav-company" onclick="goScreen('company')">
          <span class="fkey-tag">F12</span><span>Institution Setup</span>
        </button>
      </div>

      <div class="rail-hint">
        <b>Tip:</b> Press <b>F2 – F12</b> on your keyboard to switch registers quickly.
      </div>
    </aside>

    <main class="main-stage">
      <div class="stage-wrap">

        <!-- One-Click Setup Prompt (Hidden automatically once connected) -->
        <div class="setup-strip" id="first-time-bar">
          <span><b>First-time setup:</b> Activate your school or college workspace once in <b>F12 Institution Setup</b> to begin.</span>
          <button class="btn btn-primary" onclick="goScreen('company')">Open F12 Setup</button>
        </div>

        <!-- F2: DAY BOOK & GATEWAY SUMMARY -->
        <section id="scr-daybook" class="screen active">
          <div class="screen-banner">
            <div>
              <h2>Day Book &amp; Settlement Summary</h2>
              <p>Daily register of verified student fee receipts and running recovered balance.</p>
            </div>
            <div style="display:flex;gap:8px;">
              <button class="btn" onclick="loadDayBook()">Refresh Register</button>
              <button class="btn btn-accent" onclick="goScreen('brs')">Go to F4 Bank Reconciliation</button>
            </div>
          </div>

          <div class="summary-row">
            <div class="sum-box"><div class="sum-lbl">Verified Receipts</div><div class="sum-val" id="db-cnt" style="color:var(--green);">0</div></div>
            <div class="sum-box"><div class="sum-lbl">Cleared Fee Total</div><div class="sum-val" id="db-amt">₹0</div></div>
            <div class="sum-box"><div class="sum-lbl">Refunds Queued</div><div class="sum-val" id="db-ref" style="color:var(--accent);">0</div></div>
            <div class="sum-box"><div class="sum-lbl">Blocked Mismatches</div><div class="sum-val" id="db-blk" style="color:var(--red);">0</div></div>
          </div>

          <div class="sheet">
            <div class="sheet-head">
              <h3>Verified Receipt Register (Passbook Running Balance)</h3>
            </div>
            <div id="daybook-table-wrap">
              <div style="padding:22px;color:var(--muted);">No receipts posted yet today. Open <b>F4 Bank Reconciliation</b> or <b>F6 Auto-Pilot Close</b> to verify bank entries.</div>
            </div>
          </div>
        </section>

        <!-- F4: BANK RECONCILIATION (ZERO JSON — REAL CSV PICKER + VOUCHER FORM!) -->
        <section id="scr-brs" class="screen">
          <div class="screen-banner">
            <div>
              <h2>Bank Reconciliation Statement (BRS)</h2>
              <p>Match counter UPI QR scans, NEFT, and IMPS bank entries against student fee receipts.</p>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button class="btn" onclick="loadSampleBrs()">Load Sample Bank &amp; Student Entries</button>
              <button class="btn btn-accent" onclick="runBrsMatch()">Match Bank Statement Now</button>
            </div>
          </div>

          <div class="grid-2">
            <!-- Left: Bank Passbook CSV -->
            <div class="sheet">
              <div class="sheet-head">
                <h3>1. Bank Account Statement (.CSV)</h3>
                <label class="btn" style="margin:0;cursor:pointer;">
                  Import CSV File
                  <input type="file" accept=".csv,.txt" style="display:none;" onchange="handleCsvFileUpload(event)">
                </label>
              </div>
              <div style="max-height:220px;overflow:auto;" id="bank-preview-box">
                <div style="padding:18px;color:var(--muted);">Click <b>Import CSV File</b> to load your SBI, BOI, HDFC, or ICICI statement, or click <b>Load Sample Bank &amp; Student Entries</b> above.</div>
              </div>
            </div>

            <!-- Right: Simple Voucher Entry Form (NO JSON!) -->
            <div class="sheet">
              <div class="sheet-head">
                <h3>2. Pending Student Fee Receipts</h3>
                <button class="btn" onclick="clearClaimRows()">Clear List</button>
              </div>
              <div class="sheet-body" style="border-bottom:1px solid var(--line);background:#fafbfc;">
                <div style="display:grid;grid-template-columns:1fr 1.1fr 0.8fr 1.1fr 0.8fr auto;gap:6px;align-items:end;">
                  <div><label class="lbl">Student ID</label><input type="text" id="v-sid" placeholder="1MS22CS001"></div>
                  <div><label class="lbl">Name</label><input type="text" id="v-name" placeholder="Student Name"></div>
                  <div>
                    <label class="lbl">Mode</label>
                    <select id="v-mode"><option value="UPI_QR">UPI QR</option><option value="NEFT">NEFT</option><option value="IMPS">IMPS</option></select>
                  </div>
                  <div><label class="lbl">UTR or Ref No</label><input type="text" id="v-utr" placeholder="12-digit UTR" class="mono"></div>
                  <div><label class="lbl">Amount (₹)</label><input type="number" id="v-amt" placeholder="85000"></div>
                  <button class="btn btn-primary" onclick="addVoucherRow()">Add</button>
                </div>
              </div>
              <div style="max-height:155px;overflow:auto;" id="claims-preview-box">
                <div style="padding:16px;color:var(--muted);">No pending student entries added yet.</div>
              </div>
            </div>
          </div>

          <!-- Reconciliation Result Ledger -->
          <div class="sheet" id="brs-result-sheet" style="display:none;">
            <div class="sheet-head">
              <h3>3. Reconciled Voucher Register</h3>
              <div style="display:flex;gap:8px;flex-wrap:wrap;">
                <button class="btn btn-primary" onclick="postVerifiedToStudents()">Post Cleared Receipts to Student Register (F5)</button>
                <button class="btn" onclick="downloadCsv('cleared_student_fees.csv', LAST_ERP_CSV)">Export Tally Import CSV</button>
              </div>
            </div>
            <div id="brs-result-table"></div>
          </div>
        </section>

        <!-- F5: STUDENT FEE REGISTER & CAMPUS PORTAL BRIDGE -->
        <section id="scr-students" class="screen">
          <div class="screen-banner">
            <div>
              <h2>Student Fee Register &amp; Campus Portal Sync</h2>
              <p>Live student fee status synced with your school or college software.</p>
            </div>
            <div style="display:flex;gap:8px;">
              <button class="btn" onclick="loadStudentRegister()">Refresh</button>
              <button class="btn btn-red" onclick="resetStudentRegister()">Reset Demo Rows to Unpaid</button>
            </div>
          </div>

          <div class="sheet">
            <div class="sheet-head">
              <h3>Portal Connection Method</h3>
              <div style="display:flex;gap:8px;align-items:center;">
                <select id="erp-sync-mode" style="width:270px;">
                  <option value="DIRECT_SQL_AND_WEBHOOK">Direct Campus Database + Web Portal</option>
                  <option value="DIRECT_SQL_ONLY">Direct Campus Database Only</option>
                  <option value="LEGACY_TALLY_CSV_WATCH">Tally &amp; Accounting CSV Export</option>
                </select>
                <button class="btn btn-primary" onclick="saveErpMode()">Save</button>
              </div>
            </div>
            <div id="students-table-box">
              <div style="padding:20px;color:var(--muted);">Activate workspace in F12 to view student fee records.</div>
            </div>
          </div>
        </section>

        <!-- F6: AUTO-PILOT DAILY CLOSE (MODEL 2) -->
        <section id="scr-autopilot" class="screen">
          <div class="screen-banner">
            <div>
              <h2>Auto-Pilot Daily Close</h2>
              <p>Runs all 4 daily settlement steps automatically and resumes cleanly if your campus server blinks.</p>
            </div>
            <div style="display:flex;gap:8px;">
              <button class="btn btn-accent" onclick="runAutoPilotClose(false)">Run Today's Auto-Close</button>
            </div>
          </div>

          <div class="step-grid" id="ap-steps-grid">
            <div class="step-box"><div style="font-weight:700;">1. Import Bank CSV</div><div style="font-size:12px;color:var(--muted);margin-top:4px;">Ready</div></div>
            <div class="step-box"><div style="font-weight:700;">2. Match Vouchers</div><div style="font-size:12px;color:var(--muted);margin-top:4px;">Ready</div></div>
            <div class="step-box"><div style="font-weight:700;">3. Update Campus Portal</div><div style="font-size:12px;color:var(--muted);margin-top:4px;">Ready</div></div>
            <div class="step-box"><div style="font-weight:700;">4. Close Day Book</div><div style="font-size:12px;color:var(--muted);margin-top:4px;">Ready</div></div>
          </div>

          <div class="grid-2">
            <div class="sheet">
              <div class="sheet-head"><h3>Re-Verify Past Dates (Safe Backfill)</h3></div>
              <div class="sheet-body">
                <p style="margin:0 0 12px;font-size:12.5px;color:var(--muted);">Missed a few days or fixed an old statement? Re-run a date range safely without double-counting any receipts.</p>
                <div style="display:grid;grid-template-columns:1fr 1fr auto;gap:8px;align-items:end;">
                  <div><label class="lbl">From Date</label><input type="date" id="bf-start" value="2026-12-28"></div>
                  <div><label class="lbl">To Date</label><input type="date" id="bf-end" value="2026-12-31"></div>
                  <button class="btn btn-primary" onclick="runDateBackfill()">Re-Verify Dates</button>
                </div>
              </div>
            </div>

            <div class="sheet">
              <div class="sheet-head"><h3>Daily Closing History</h3></div>
              <div id="ap-history-box" style="max-height:170px;overflow:auto;">
                <div style="padding:16px;color:var(--muted);">No daily closes recorded yet.</div>
              </div>
            </div>
          </div>
        </section>

        <!-- F8: REFUNDS, BLOCKED SCREENSHOTS & FAILED PORTAL UPDATES -->
        <section id="scr-exceptions" class="screen">
          <div class="screen-banner">
            <div>
              <h2>Refunds, Blocked Screenshots &amp; Failed Updates</h2>
              <p>Review double-paid refunds, tampered screenshots, and any portal updates needing retry.</p>
            </div>
            <button class="btn" onclick="downloadCsv('bank_neft_refunds.csv', LAST_REFUND_CSV)">Export Bank NEFT Refund CSV</button>
          </div>

          <div class="sheet">
            <div class="sheet-head"><h3>Duplicate Credits &amp; Blocked Tampered Receipts</h3></div>
            <div id="exceptions-brs-box">
              <div style="padding:18px;color:var(--muted);">Run F4 Bank Reconciliation or F6 Auto-Pilot Close to populate exceptions.</div>
            </div>
          </div>

          <div class="sheet">
            <div class="sheet-head">
              <h3>Failed Campus Portal Updates (Waiting Line Quarantine)</h3>
              <button class="btn" onclick="loadAutoPilotStatus()">Refresh</button>
            </div>
            <div id="failed-updates-box">
              <div style="padding:18px;color:var(--muted);">Zero failed portal updates. All healthy records synced cleanly.</div>
            </div>
          </div>
        </section>

        <!-- F11: FEATURES & ASSISTANT (CLEAN TALLY-STYLE YES/NO SWITCHES — ZERO MESSY JSON DUMPS!) -->
        <section id="scr-features" class="screen">
          <div class="screen-banner">
            <div>
              <h2>Company Features &amp; Assistant Access</h2>
              <p>Enable or disable payment channels and external AI assistant (MCP) integration.</p>
            </div>
            <button class="btn btn-primary" onclick="copyCleanMcpSetup()">Copy Assistant Connection Setup</button>
          </div>

          <div class="sheet">
            <div class="sheet-head"><h3>Accounting &amp; Recovery Features</h3></div>
            <div class="sheet-body">
              <div class="feat-row">
                <div>
                  <b>Enable Counter UPI QR, NEFT &amp; IMPS Bank Statement Matching</b>
                  <div style="font-size:12px;color:var(--muted);">Reconcile bank CSV passbooks without requiring an online payment gateway.</div>
                </div>
                <select class="yn-select"><option>Yes</option><option>No</option></select>
              </div>
              <div class="feat-row">
                <div>
                  <b>Block Edited or Uncredited Payment Screenshots Automatically</b>
                  <div style="font-size:12px;color:var(--muted);">Hold fee receipts whenever bank credit amount differs from claimed receipt.</div>
                </div>
                <select class="yn-select"><option>Yes</option><option>No</option></select>
              </div>
              <div class="feat-row">
                <div>
                  <b>Enable External Assistant Connection (Model Context Protocol)</b>
                  <div style="font-size:12px;color:var(--muted);">Allows authorized desktop AI tools to query balances and verify UTRs.</div>
                </div>
                <select class="yn-select" id="mcp-yesno"><option value="yes">Yes</option><option value="no">No</option></select>
              </div>
              <div class="feat-row">
                <div>
                  <b>Optional Online Payment Gateway Recovery (Razorpay)</b>
                  <div style="font-size:12px;color:var(--muted);">Capture timed-out online fee checkouts or issue fresh payment retry links.</div>
                </div>
                <div style="display:flex;gap:8px;align-items:center;">
                  <input type="text" id="opt-gw-id" placeholder="Online Payment ID" style="width:170px;" class="mono">
                  <button class="btn" onclick="quickGatewayRecover()">Recover Online Payment</button>
                </div>
              </div>
              <div id="opt-gw-msg" style="margin-top:10px;font-size:12.5px;"></div>
            </div>
          </div>
        </section>

        <!-- F12: INSTITUTION SETUP (ONE-CLICK WORKSPACE ACTIVATION, MASKED CREDENTIALS!) -->
        <section id="scr-company" class="screen">
          <div class="screen-banner">
            <div>
              <h2>Institution Setup &amp; Workspace Access</h2>
              <p>Register or connect your school, college, or business accounts desk.</p>
            </div>
          </div>

          <div class="sheet" id="company-create-sheet">
            <div class="sheet-head"><h3>1-Click Institution Workspace Activation</h3></div>
            <div class="sheet-body">
              <div style="display:grid;grid-template-columns:1.3fr 1.3fr 0.9fr auto;gap:10px;align-items:end;">
                <div>
                  <label class="lbl">Institution or Company Name</label>
                  <input type="text" id="comp-name" placeholder="e.g. National Degree College">
                </div>
                <div>
                  <label class="lbl">Accounts Desk Email</label>
                  <input type="text" id="comp-email" placeholder="accounts@college.edu.in">
                </div>
                <div>
                  <label class="lbl">Role</label>
                  <select id="comp-role">
                    <option value="recover">Accounts Admin (Full)</option>
                    <option value="read_only">Auditor (View Only)</option>
                  </select>
                </div>
                <button class="btn btn-accent" onclick="oneClickActivateWorkspace()">Activate Workspace</button>
              </div>

              <details style="margin-top:16px;">
                <summary style="cursor:pointer;font-size:12.5px;color:var(--muted);font-weight:600;">Already have an access key from another workstation? Connect here</summary>
                <div style="display:flex;gap:8px;margin-top:10px;max-width:520px;">
                  <input type="password" id="existing-key-inp" placeholder="Paste access key" class="mono">
                  <button class="btn btn-primary" onclick="connectExistingKey()">Connect</button>
                </div>
              </details>
              <div id="comp-msg" style="margin-top:10px;font-size:12.5px;"></div>
            </div>
          </div>

          <div class="sheet" id="company-active-sheet" style="display:none;">
            <div class="sheet-head">
              <h3>Connected Workspace</h3>
              <button class="btn btn-red" onclick="disconnectWorkspace()">Disconnect This PC</button>
            </div>
            <div class="sheet-body" style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;">
              <div>
                <div style="font-size:15px;font-weight:700;" id="act-inst-title">Institution</div>
                <div style="font-size:12.5px;color:var(--muted);margin-top:3px;">Active Credential: <span class="mono" id="act-masked-key">••••••••••••</span> (Stored securely on this PC)</div>
              </div>
              <button class="btn" onclick="copyActiveKey()">Copy Key for Backup</button>
            </div>
          </div>
        </section>

      </div>
    </main>
  </div>

<script>
let ACTIVE_KEY = localStorage.getItem("ph_desktop_api_key") || "";
let BANK_CSV_TEXT = "";
let STUDENT_CLAIMS = [];
let LAST_RECON_RESULTS = [];
let LAST_ERP_PAYLOAD = [];
let LAST_ERP_CSV = "";
let LAST_REFUND_CSV = "";

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const maskKey = (k) => (!k || k.length < 10) ? "••••••••••••" : ("••••••••••••" + k.slice(-4));

const SCREEN_KEYS = {
  F2: "daybook",
  F4: "brs",
  F5: "students",
  F6: "autopilot",
  F8: "exceptions",
  F11: "features",
  F12: "company"
};

document.addEventListener("keydown", (e) => {
  if (SCREEN_KEYS[e.key]) {
    e.preventDefault();
    goScreen(SCREEN_KEYS[e.key]);
  }
});

function goScreen(name) {
  document.querySelectorAll(".screen").forEach((s) => s.classList.remove("active"));
  document.querySelectorAll(".fkey-btn").forEach((b) => b.classList.remove("active"));
  const scr = document.getElementById("scr-" + name);
  const nav = document.getElementById("nav-" + name);
  if (scr) scr.classList.add("active");
  if (nav) nav.classList.add("active");

  if (name === "daybook") loadDayBook();
  if (name === "students") loadStudentRegister();
  if (name === "autopilot" || name === "exceptions") loadAutoPilotStatus();
}

async function cloudCall(method, path, body) {
  const r = await fetch("/local-proxy" + path, {
    method,
    headers: { "Content-Type": "application/json", "X-API-Key": ACTIVE_KEY },
    body: body !== undefined ? JSON.stringify(body) : undefined
  });
  const data = await r.json();
  return { status: r.status, data };
}

function updateWorkspaceBanner(connected, instName = "") {
  const dot = document.getElementById("top-dot");
  const txt = document.getElementById("top-conn-txt");
  const comp = document.getElementById("top-company");
  const bar = document.getElementById("first-time-bar");
  const activeSheet = document.getElementById("company-active-sheet");

  if (connected) {
    dot.className = "dot ok";
    txt.textContent = "Connected";
    comp.textContent = instName;
    bar.style.display = "none";
    activeSheet.style.display = "block";
    document.getElementById("act-inst-title").textContent = instName;
    document.getElementById("act-masked-key").textContent = maskKey(ACTIVE_KEY);
  } else {
    dot.className = "dot";
    txt.textContent = "Setup Required (F12)";
    comp.textContent = "No Institution Selected";
    bar.style.display = "flex";
    activeSheet.style.display = "none";
  }
}

async function verifySavedKey(keyToVerify) {
  ACTIVE_KEY = (keyToVerify || "").trim();
  if (!ACTIVE_KEY) { updateWorkspaceBanner(false); return false; }
  const { status, data } = await cloudCall("GET", "/api/v1/keys/verify");
  if (status === 200 && data.ok) {
    localStorage.setItem("ph_desktop_api_key", ACTIVE_KEY);
    updateWorkspaceBanner(true, data.key.institution_name);
    loadDayBook();
    return true;
  }
  ACTIVE_KEY = "";
  updateWorkspaceBanner(false);
  return false;
}

async function oneClickActivateWorkspace() {
  const name = document.getElementById("comp-name").value.trim();
  const email = document.getElementById("comp-email").value.trim();
  const scope = document.getElementById("comp-role").value;
  const msg = document.getElementById("comp-msg");
  if (!name || !email) {
    msg.style.color = "var(--red)";
    msg.textContent = "Please enter your institution name and accounts email.";
    return;
  }
  const { status, data } = await cloudCall("POST", "/api/v1/keys/create", {
    institution_name: name,
    official_email: email,
    scope: scope
  });
  if (status === 201 && data.ok) {
    await verifySavedKey(data.api_key_show_once);
    msg.style.color = "var(--green)";
    msg.textContent = "Workspace activated and connected on this PC.";
  } else {
    msg.style.color = "var(--red)";
    msg.textContent = (data && data.message) || "Could not activate workspace.";
  }
}

async function connectExistingKey() {
  const val = document.getElementById("existing-key-inp").value.trim();
  const ok = await verifySavedKey(val);
  document.getElementById("existing-key-inp").value = "";
  const msg = document.getElementById("comp-msg");
  msg.style.color = ok ? "var(--green)" : "var(--red)";
  msg.textContent = ok ? "Connected to existing workspace." : "Invalid or revoked key.";
}

function copyActiveKey() {
  if (!ACTIVE_KEY) return;
  navigator.clipboard.writeText(ACTIVE_KEY);
  alert("Access key copied to clipboard.");
}

function disconnectWorkspace() {
  ACTIVE_KEY = "";
  localStorage.removeItem("ph_desktop_api_key");
  updateWorkspaceBanner(false);
}

/* F4: BRS Functions */
function renderBankPreview() {
  const box = document.getElementById("bank-preview-box");
  const lines = (BANK_CSV_TEXT || "").trim().split(/\r?\n/).filter(Boolean);
  if (lines.length <= 1) {
    box.innerHTML = `<div style="padding:18px;color:var(--muted);">No bank statement rows loaded.</div>`;
    return;
  }
  const rows = lines.slice(1).map((line) => {
    const parts = line.split(",");
    return { date: parts[0] || "", nar: parts[1] || "", cr: parts[2] || "0" };
  });
  box.innerHTML = `<table>
    <thead><tr><th>Date</th><th>Bank Passbook Narration</th><th class="num">Credit (₹)</th></tr></thead>
    <tbody>${rows.map((r) => `<tr>
      <td class="mono">${esc(r.date)}</td>
      <td style="font-size:12px;">${esc(r.nar)}</td>
      <td class="num"><b>₹${Number(r.cr || 0).toLocaleString("en-IN")}</b></td>
    </tr>`).join("")}</tbody>
  </table>`;
}

function renderClaimsPreview() {
  const box = document.getElementById("claims-preview-box");
  if (!STUDENT_CLAIMS.length) {
    box.innerHTML = `<div style="padding:16px;color:var(--muted);">No pending student entries added yet.</div>`;
    return;
  }
  box.innerHTML = `<table>
    <thead><tr><th>Student ID</th><th>Name</th><th>Mode</th><th>UTR</th><th class="num">Claimed (₹)</th></tr></thead>
    <tbody>${STUDENT_CLAIMS.map((c) => `<tr>
      <td class="mono"><b>${esc(c.student_id)}</b></td>
      <td>${esc(c.student_name)}</td>
      <td>${esc(c.rail.replace("_", " "))}</td>
      <td class="mono">${esc(c.claimed_utr)}</td>
      <td class="num">₹${Number(c.claimed_amount_inr).toLocaleString("en-IN")}</td>
    </tr>`).join("")}</tbody>
  </table>`;
}

function handleCsvFileUpload(ev) {
  const file = ev.target.files && ev.target.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = (e) => {
    BANK_CSV_TEXT = String(e.target.result || "");
    renderBankPreview();
  };
  reader.readAsText(file);
}

function addVoucherRow() {
  const sid = document.getElementById("v-sid").value.trim().toUpperCase();
  const sname = document.getElementById("v-name").value.trim() || "Student";
  const rail = document.getElementById("v-mode").value;
  const utr = document.getElementById("v-utr").value.trim();
  const amt = parseFloat(document.getElementById("v-amt").value || "0");
  if (!sid || !utr || amt <= 0) {
    alert("Enter Student ID, UTR number, and Amount.");
    return;
  }
  STUDENT_CLAIMS.unshift({ student_id: sid, student_name: sname, rail: rail, claimed_utr: utr, claimed_amount_inr: amt, age_minutes: 45 });
  document.getElementById("v-sid").value = "";
  document.getElementById("v-name").value = "";
  document.getElementById("v-utr").value = "";
  document.getElementById("v-amt").value = "";
  renderClaimsPreview();
}

function clearClaimRows() {
  STUDENT_CLAIMS = [];
  renderClaimsPreview();
}

async function loadSampleBrs() {
  if (!ACTIVE_KEY) { goScreen("company"); return; }
  const { status, data } = await cloudCall("GET", "/api/v1/rails/sample-statement");
  if (status !== 200) return;
  BANK_CSV_TEXT = data.statement_csv;
  STUDENT_CLAIMS = data.sample_claims || [];
  renderBankPreview();
  renderClaimsPreview();
}

async function runBrsMatch() {
  if (!ACTIVE_KEY) { goScreen("company"); return; }
  if (!BANK_CSV_TEXT.trim()) {
    await loadSampleBrs();
  }
  const { status, data } = await cloudCall("POST", "/api/v1/rails/reconcile-statement", {
    statement_csv: BANK_CSV_TEXT,
    claims: STUDENT_CLAIMS
  });
  if (status !== 200 || !data.ok) {
    alert((data && data.message) || "Unable to reconcile statement.");
    return;
  }
  LAST_RECON_RESULTS = data.results || [];
  LAST_ERP_PAYLOAD = data.erp_sync_payload || [];
  LAST_ERP_CSV = data.erp_import_csv || "";
  LAST_REFUND_CSV = data.neft_refund_csv || "";

  document.getElementById("db-cnt").textContent = data.recovered_for_erp_sync;
  const totalCleared = LAST_ERP_PAYLOAD.reduce((acc, x) => acc + Number(x.amount_inr || 0), 0);
  document.getElementById("db-amt").textContent = "₹" + totalCleared.toLocaleString("en-IN");
  document.getElementById("db-ref").textContent = data.duplicate_refunds_queued;
  document.getElementById("db-blk").textContent = data.fraud_or_uncredited_holds;

  document.getElementById("brs-result-sheet").style.display = "block";
  const friendlyVerdict = {
    RECOVERED_VERIFIED_IN_BANK: ["Cleared in Bank", "st-ok"],
    DUPLICATE_BANK_CREDIT_REFUND_QUEUED: ["Double Paid • Refund Queued", "st-info"],
    TAMPERED_AMOUNT_MISMATCH_BLOCKED: ["Blocked • Edited Receipt", "st-bad"],
    IN_TRANSIT_RBI_NEFT_BATCH: ["In NEFT Clearing Batch", "st-warn"],
    UNCREDITED_UTR_HOLD_RECEIPT: ["Uncredited • Hold Receipt", "st-bad"]
  };

  document.getElementById("brs-result-table").innerHTML = `<table>
    <thead><tr><th>Student ID</th><th>Student Name</th><th>Mode</th><th>UTR</th><th class="num">Claimed (₹)</th><th class="num">Bank Credit (₹)</th><th>Status</th><th>Remarks</th></tr></thead>
    <tbody>${LAST_RECON_RESULTS.map((r) => {
      const [lbl, cls] = friendlyVerdict[r.verdict] || [r.verdict, "st-warn"];
      return `<tr>
        <td class="mono"><b>${esc(r.student_id)}</b></td>
        <td>${esc(r.student_name)}</td>
        <td>${esc(r.rail.replace("_", " "))}</td>
        <td class="mono">${esc(r.claimed_utr)}</td>
        <td class="num">₹${Number(r.claimed_amount_inr).toLocaleString("en-IN")}</td>
        <td class="num"><b>₹${Number(r.bank_credited_inr).toLocaleString("en-IN")}</b></td>
        <td><span class="status-tag ${cls}">${esc(lbl)}</span></td>
        <td style="font-size:12px;color:var(--ink-soft);">${esc(r.recovery_output)}</td>
      </tr>`;
    }).join("")}</tbody>
  </table>`;

  renderExceptionsFromBrs();
}

function renderExceptionsFromBrs() {
  const exRows = LAST_RECON_RESULTS.filter((r) => r.verdict !== "RECOVERED_VERIFIED_IN_BANK");
  const box = document.getElementById("exceptions-brs-box");
  if (!exRows.length) {
    box.innerHTML = `<div style="padding:18px;color:var(--muted);">No duplicate or blocked entries in current batch.</div>`;
    return;
  }
  box.innerHTML = `<table>
    <thead><tr><th>Student</th><th>UTR</th><th class="num">Claimed (₹)</th><th class="num">Bank Credit (₹)</th><th>Action Taken</th></tr></thead>
    <tbody>${exRows.map((r) => `<tr>
      <td><b>${esc(r.student_id)}</b> • ${esc(r.student_name)}</td>
      <td class="mono">${esc(r.claimed_utr)}</td>
      <td class="num">₹${Number(r.claimed_amount_inr).toLocaleString("en-IN")}</td>
      <td class="num">₹${Number(r.bank_credited_inr).toLocaleString("en-IN")}</td>
      <td style="font-size:12px;">${esc(r.recovery_output)}</td>
    </tr>`).join("")}</tbody>
  </table>`;
}

async function postVerifiedToStudents() {
  if (!LAST_ERP_PAYLOAD.length) return;
  const { status, data } = await cloudCall("POST", "/api/v1/bridge/sync-erp", { items: LAST_ERP_PAYLOAD });
  if (status === 200 && data.ok) {
    goScreen("students");
  } else {
    alert((data && data.message) || "Unable to post to student register.");
  }
}

/* F5: Student Fee Register */
async function loadStudentRegister() {
  if (!ACTIVE_KEY) return;
  const { status, data } = await cloudCall("GET", "/api/v1/bridge/erp-table");
  if (status !== 200 || !data.students) return;
  document.getElementById("students-table-box").innerHTML = `<table>
    <thead><tr><th>Student ID</th><th>Student Name</th><th class="num">Tuition Fee Due (₹)</th><th>Fee Status</th><th>Verified UTR</th><th>Mode</th></tr></thead>
    <tbody>${data.students.map((s) => `<tr>
      <td class="mono"><b>${esc(s.student_id)}</b></td>
      <td>${esc(s.student_name)}</td>
      <td class="num">₹${Number(s.fee_due_inr).toLocaleString("en-IN")}</td>
      <td>${s.fee_status === "PAID_RECOVERED" ? '<span class="status-tag st-ok">Cleared (Paid)</span>' : '<span class="status-tag st-warn">Pending</span>'}</td>
      <td class="mono">${esc(s.verified_utr || "—")}</td>
      <td>${esc(s.payment_rail ? s.payment_rail.replace("_", " ") : "—")}</td>
    </tr>`).join("")}</tbody>
  </table>`;
}

async function saveErpMode() {
  await cloudCall("POST", "/api/v1/bridge/configure", { mode: document.getElementById("erp-sync-mode").value });
  alert("Portal connection method saved.");
}

async function resetStudentRegister() {
  await cloudCall("POST", "/api/v1/bridge/reset-erp", {});
  loadStudentRegister();
}

/* F2: Day Book */
async function loadDayBook() {
  if (!ACTIVE_KEY) return;
  const { status, data } = await cloudCall("GET", "/api/v1/ledger/sql-analytics");
  if (status !== 200 || !data.ok) return;
  const rows = data.passbook_running_balance || [];
  if (!rows.length) return;
  document.getElementById("daybook-table-wrap").innerHTML = `<table>
    <thead><tr><th>Voucher #</th><th>Student or Ref</th><th>Mode</th><th>Status</th><th class="num">Receipt Amount (₹)</th><th class="num">Running Total (₹)</th></tr></thead>
    <tbody>${rows.slice(0, 15).map((r) => `<tr>
      <td class="mono">VCH-${r.seq}</td>
      <td class="mono"><b>${esc(r.case_id)}</b></td>
      <td>${esc(String(r.rail).replace("_", " "))}</td>
      <td><span class="status-tag st-ok">Posted</span></td>
      <td class="num">₹${Number(r.amount_inr).toLocaleString("en-IN")}</td>
      <td class="num"><b>₹${Number(r.running_recovered_inr).toLocaleString("en-IN")}</b></td>
    </tr>`).join("")}</tbody>
  </table>`;
}

/* F6: Auto-Pilot Daily Close & Backfill */
function paintAutoPilot(data) {
  if (!data || !data.ok) return;
  const steps = data.steps || [];
  document.getElementById("ap-steps-grid").innerHTML = steps.map((s) => {
    const cls = s.status === "SUCCESS" ? "done" : (s.status === "FAILED" ? "failed" : "");
    const stTxt = s.status === "SUCCESS" ? "Completed" : (s.status === "FAILED" ? "Paused — Will Resume Here" : "Pending");
    return `<div class="step-box ${cls}">
      <div style="font-weight:700;font-size:13px;">${esc(s.step_label)}</div>
      <div style="font-size:12px;margin-top:4px;font-weight:600;">${esc(stTxt)}</div>
    </div>`;
  }).join("");

  const hist = data.daily_close_book || [];
  if (hist.length) {
    document.getElementById("ap-history-box").innerHTML = `<table>
      <thead><tr><th>Close Date</th><th class="num">Cleared</th><th class="num">Amount (₹)</th><th class="num">Blocked</th></tr></thead>
      <tbody>${hist.map((h) => `<tr>
        <td class="mono">${esc(h.close_date)}</td>
        <td class="num">${h.verified_count}</td>
        <td class="num"><b>₹${Number(h.verified_inr).toLocaleString("en-IN")}</b></td>
        <td class="num">${h.blocked_tampered_count}</td>
      </tr>`).join("")}</tbody>
    </table>`;
  }

  const failed = data.failed_updates_box || [];
  const fBox = document.getElementById("failed-updates-box");
  if (!failed.length) {
    fBox.innerHTML = `<div style="padding:18px;color:var(--muted);">Zero failed portal updates. All healthy records synced cleanly.</div>`;
  } else {
    fBox.innerHTML = `<table>
      <thead><tr><th>Student</th><th>UTR</th><th class="num">Amount (₹)</th><th>Reason Isolated</th><th>Action</th></tr></thead>
      <tbody>${failed.map((f) => `<tr>
        <td><b>${esc(f.student_id)}</b> • ${esc(f.student_name)}</td>
        <td class="mono">${esc(f.verified_utr)}</td>
        <td class="num">₹${Number(f.amount_inr).toLocaleString("en-IN")}</td>
        <td style="font-size:12px;color:var(--red);">${esc(f.last_error)}</td>
        <td><button class="btn btn-primary" onclick="retryFailedUpdate('${esc(f.job_id)}')">Retry Update</button></td>
      </tr>`).join("")}</tbody>
    </table>`;
  }
}

async function loadAutoPilotStatus() {
  if (!ACTIVE_KEY) return;
  const { status, data } = await cloudCall("GET", "/api/v1/autopilot/status");
  if (status === 200) paintAutoPilot(data);
}

async function runAutoPilotClose(forceAll) {
  if (!ACTIVE_KEY) { goScreen("company"); return; }
  const { status, data } = await cloudCall("POST", "/api/v1/autopilot/run", {
    statement_csv: BANK_CSV_TEXT,
    force_rerun_all: Boolean(forceAll)
  });
  if (status === 200) {
    paintAutoPilot(data);
    loadDayBook();
  }
}

async function runDateBackfill() {
  if (!ACTIVE_KEY) { goScreen("company"); return; }
  const s = document.getElementById("bf-start").value;
  const e = document.getElementById("bf-end").value;
  const { status, data } = await cloudCall("POST", "/api/v1/autopilot/backfill", { start_date: s, end_date: e });
  if (status === 200 && data.ok) {
    loadAutoPilotStatus();
    alert(`Re-verified ${data.days_backfilled} day(s) cleanly with zero duplicate entries.`);
  }
}

async function retryFailedUpdate(jobId) {
  const { status } = await cloudCall("POST", "/api/v1/autopilot/retry-failed", { job_id: jobId });
  if (status === 200) loadAutoPilotStatus();
}

/* F11: Assistant & Optional Gateway */
function copyCleanMcpSetup() {
  if (!ACTIVE_KEY) { goScreen("company"); return; }
  const enabled = document.getElementById("mcp-yesno").value === "yes";
  const cfg = {
    mcpServers: {
      "payment-helper": {
        command: "python",
        args: ["mcp_server.py"],
        env: { PAYMENT_HELPER_API_KEY: ACTIVE_KEY },
        disabled: !enabled
      }
    }
  };
  navigator.clipboard.writeText(JSON.stringify(cfg, null, 2));
  alert("Assistant connection setup copied to clipboard.");
}

async function quickGatewayRecover() {
  if (!ACTIVE_KEY) { goScreen("company"); return; }
  const cid = document.getElementById("opt-gw-id").value.trim();
  const box = document.getElementById("opt-gw-msg");
  if (!cid) { box.textContent = "Enter an online payment ID first."; return; }
  const { status, data } = await cloudCall("POST", "/api/v1/recovery/execute", {
    case_id: cid,
    action: "AUTO",
    idempotency_key: "f11_" + cid
  });
  if (status === 200 && data.ok) {
    box.style.color = "var(--green)";
    box.textContent = `Completed: ${data.executed_action} (${data.new_status})` + (data.retry_short_url ? ` • Retry Link: ${data.retry_short_url}` : "");
  } else {
    box.style.color = "var(--red)";
    box.textContent = (data && data.message) || "Could not recover payment ID.";
  }
}

function downloadCsv(filename, content) {
  if (!content) { alert("Run Bank Reconciliation first to generate export rows."); return; }
  const blob = new Blob([content], { type: "text/csv;charset=utf-8;" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
}

if (ACTIVE_KEY) {
  verifySavedKey(ACTIVE_KEY);
}
</script>
</body>
</html>
"""


class DesktopConsoleHandler(BaseHTTPRequestHandler):
    cloud_url = CLOUD_URL

    def log_message(self, fmt: str, *args: object) -> None:
        return

    def _send(self, code: int, content_type: str, raw: bytes) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _proxy_to_cloud(self) -> None:
        sub_path = self.path[len("/local-proxy"):]
        target = f"{self.cloud_url}{sub_path}"
        length = int(self.headers.get("Content-Length", "0") or "0")
        body = self.rfile.read(length) if length > 0 else None
        headers = {
            "Accept": "application/json",
            "User-Agent": "PaymentHelper-Desktop-Accounting",
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
        api_key = self.headers.get("X-API-Key", "").strip()
        if api_key:
            headers["X-API-Key"] = api_key

        req = urllib.request.Request(target, data=body, headers=headers, method=self.command)
        try:
            with urllib.request.urlopen(req, timeout=18) as resp:
                self._send(resp.status, "application/json; charset=utf-8", resp.read())
        except urllib.error.HTTPError as exc:
            self._send(exc.code, "application/json; charset=utf-8", exc.read())
        except Exception as exc:
            err = json.dumps({"ok": False, "error": "CLOUD_UNREACHABLE", "message": str(exc)}).encode("utf-8")
            self._send(502, "application/json; charset=utf-8", err)

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            self._send(200, "text/html; charset=utf-8", DESKTOP_HTML.encode("utf-8"))
            return
        if self.path.startswith("/local-proxy/"):
            self._proxy_to_cloud()
            return
        self._send(404, "application/json", b'{"error":"not_found"}')

    def do_POST(self) -> None:
        if self.path.startswith("/local-proxy/"):
            self._proxy_to_cloud()
            return
        self._send(404, "application/json", b'{"error":"not_found"}')


def _open_standalone_desktop_window(url: str) -> None:
    candidates: list[str] = []
    if sys.platform.startswith("win"):
        prog_files = [
            os.environ.get("ProgramFiles", r"C:\Program Files"),
            os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
            os.environ.get("LOCALAPPDATA", ""),
        ]
        for base in prog_files:
            if not base:
                continue
            candidates.append(os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"))
            candidates.append(os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"))
    else:
        for name in ("google-chrome", "chromium", "microsoft-edge"):
            found = shutil.which(name)
            if found:
                candidates.append(found)

    for exe in candidates:
        if os.path.isfile(exe):
            try:
                subprocess.Popen([exe, f"--app={url}", "--window-size=1200,780"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return
            except Exception:
                pass
    webbrowser.open(url)


def main() -> None:
    parser = argparse.ArgumentParser(description="Launch Payment Helper — Desktop Accounting & Recovery Console")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--cloud", default=CLOUD_URL, help="Payment Helper cloud backend URL")
    parser.add_argument("--no-window", action="store_true", help="Run local daemon without opening UI window")
    args = parser.parse_args()

    DesktopConsoleHandler.cloud_url = args.cloud.rstrip("/")
    server = ThreadingHTTPServer(("127.0.0.1", args.port), DesktopConsoleHandler)
    local_url = f"http://127.0.0.1:{args.port}"
    print(f"Payment Helper Desktop Console active at {local_url}")
    print("Press Ctrl+C to stop.")

    if not args.no_window:
        threading.Timer(0.4, _open_standalone_desktop_window, args=(local_url,)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nPayment Helper stopped.")
        server.server_close()


if __name__ == "__main__":
    main()
