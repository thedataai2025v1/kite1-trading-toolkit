/**
 * Kite1 Portfolio Google Apps Script  —  FINAL VERSION
 *
 * Deploy as Web App: Execute as "Me", Who has access "Anyone".
 * Paste the deployment URL into Kite1/.env as GOOGLE_SHEET_WEB_APP_URL.
 *
 * doGet  → returns { symbols: [...currently-Open symbols...] }
 * doPost → closes sold rows first, then appends new buy rows with live formulas
 */


// ════════════════════════════════════════════════════════════════════════════
//  doGet — return list of symbols currently marked "Open" in the sheet
// ════════════════════════════════════════════════════════════════════════════
function doGet(e) {
  var ss    = SpreadsheetApp.getActiveSpreadsheet();
  var sheet = ss.getSheetByName("portfolio");
  if (!sheet || sheet.getLastRow() <= 1)
    return jsonResp({ symbols: [] });

  var headers   = sheet.getRange(1, 1, 1, sheet.getLastColumn()).getValues()[0];
  var symCol    = headers.indexOf("Symbol");
  var statusCol = headers.indexOf("Status");
  var rows      = sheet.getRange(2, 1, sheet.getLastRow() - 1, sheet.getLastColumn()).getValues();
  var open      = rows
    .filter(function(r) { return r[statusCol] === "Open"; })
    .map(function(r) { return r[symCol]; });
  return jsonResp({ symbols: open });
}


// ════════════════════════════════════════════════════════════════════════════
//  doPost — close sold rows FIRST, then append new buy rows
// ════════════════════════════════════════════════════════════════════════════
function doPost(e) {
  try {
    const payload   = JSON.parse(e.postData.contents);
    const sheetName = payload.sheet || "portfolio";
    const ss        = SpreadsheetApp.getActiveSpreadsheet();
    const sheet     = ss.getSheetByName(sheetName);
    if (!sheet) return jsonResp({ ok: false, error: "Sheet '" + sheetName + "' not found" });

    const headers = sheet.getRange(1, 1, 1, sheet.getLastColumn()).getValues()[0];
    const colIdx  = {};
    headers.forEach((h, i) => { colIdx[h] = i; });   // 0-based

    // ── STEP 1: Close sold rows ──────────────────────────────────────────────
    // Do this BEFORE appending new rows so the data snapshot is clean.
    const closeDetails = payload.close_details || [];
    if (closeDetails.length > 0) {
      const data    = sheet.getDataRange().getValues();  // snapshot before new rows
      const symCol  = colIdx["Symbol"];
      const statCol = colIdx["Status"];

      closeDetails.forEach(detail => {
        const sym = detail["Symbol"];
        for (let r = 1; r < data.length; r++) {        // skip header row 0
          if (data[r][symCol] === sym && data[r][statCol] === "Open") {
            const rowNum = r + 1;   // 1-indexed sheet row

            sheet.getRange(rowNum, statCol + 1).setValue("Closed");

            if (detail["Sold Date"]  && colIdx["Sold Date"]  !== undefined)
              sheet.getRange(rowNum, colIdx["Sold Date"]  + 1).setValue(detail["Sold Date"]);
            if (detail["Sold Price"] && colIdx["Sold Price"] !== undefined)
              sheet.getRange(rowNum, colIdx["Sold Price"] + 1).setValue(detail["Sold Price"]);
            if (detail["Sold Qty"]   && colIdx["Sold Qty"]   !== undefined)
              sheet.getRange(rowNum, colIdx["Sold Qty"]   + 1).setValue(detail["Sold Qty"]);
            if (detail["Final Sold Value"] && colIdx["Final Sold Value"] !== undefined)
              sheet.getRange(rowNum, colIdx["Final Sold Value"] + 1).setValue(detail["Final Sold Value"]);

            // Net Profit/Loss = Final Sold Value − Total Invested
            if (detail["Final Sold Value"] && colIdx["Net Profit/Loss"] !== undefined
                && colIdx["Total Invested"] !== undefined) {
              const invested = data[r][colIdx["Total Invested"]];
              if (invested) {
                const netPL = Math.round((detail["Final Sold Value"] - invested) * 100) / 100;
                sheet.getRange(rowNum, colIdx["Net Profit/Loss"] + 1).setValue(netPL);

                if (colIdx["Net %"] !== undefined) {
                  // Store as decimal (e.g. 0.1103) — formatSheet applies "0.00%" to show "11.03%"
                  const netPct = Math.round(netPL / invested * 100000) / 100000;
                  sheet.getRange(rowNum, colIdx["Net %"] + 1).setValue(netPct);
                }
              }
            }

            break;  // matched first Open row for this symbol
          }
        }
      });
    }

    // ── STEP 2: Append new buy rows ──────────────────────────────────────────
    const newRows = payload.rows || [];
    newRows.forEach(row => {
      // Build ordered values array from sheet headers
      const vals = headers.map(h => {
        if (!h || h === "_exchange") return "";   // skip helper / empty columns
        return row[h] !== undefined ? row[h] : "";
      });
      sheet.appendRow(vals);

      const newRowNum = sheet.getLastRow();
      const exchange  = row["_exchange"] || "NSE";
      const sym       = String(row["Symbol"] || "").trim();

      // Replace static LTP with live GOOGLEFINANCE price formula
      const ltpCol = colIdx["LTP"];
      if (ltpCol !== undefined && sym) {
        const ticker = (exchange === "BSE" ? "BOM:" : "NSE:") + sym;
        sheet.getRange(newRowNum, ltpCol + 1)
             .setFormula('=GOOGLEFINANCE("' + ticker + '","price")');
      }

      // Running P/L (Rs) = (LTP − Bought Price) × Qty
      const rlCol = colIdx["Running P/L (Rs)"];
      const bpCol = colIdx["Bought Price"];
      const qCol  = colIdx["Qty"];
      if (rlCol !== undefined && ltpCol !== undefined && bpCol !== undefined && qCol !== undefined) {
        const ltpRef = colLetter(ltpCol + 1) + newRowNum;
        const bpRef  = colLetter(bpCol  + 1) + newRowNum;
        const qRef   = colLetter(qCol   + 1) + newRowNum;
        sheet.getRange(newRowNum, rlCol + 1)
             .setFormula("=(" + ltpRef + "-" + bpRef + ")*" + qRef);
      }

      // Running P/L (%) = (LTP − Bought Price) / Bought Price × 100
      const rpCol = colIdx["Running P/L (%)"];
      if (rpCol !== undefined && ltpCol !== undefined && bpCol !== undefined) {
        const ltpRef2 = colLetter(ltpCol + 1) + newRowNum;
        const bpRef2  = colLetter(bpCol  + 1) + newRowNum;
        sheet.getRange(newRowNum, rpCol + 1)
             .setFormula("=IF(" + bpRef2 + ">0,(" + ltpRef2 + "-" + bpRef2 + ")/" + bpRef2 + "*100,0)");
      }
    });

    // ── STEP 3: Reformat + refresh summary ───────────────────────────────────
    formatSheet(sheet);
    updateSummarySheet(ss);

    return jsonResp({ ok: true, added: newRows.length, closed: closeDetails.length });

  } catch (err) {
    return jsonResp({ ok: false, error: err.toString() });
  }
}


function jsonResp(obj) {
  return ContentService
    .createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}

// Convert 1-based column number → letter(s): 1→A, 26→Z, 27→AA …
function colLetter(n) {
  var s = "";
  while (n > 0) { n--; s = String.fromCharCode(65 + (n % 26)) + s; n = Math.floor(n / 26); }
  return s;
}


// ════════════════════════════════════════════════════════════════════════════
//  formatSheet — banding, headers, conditional formatting
// ════════════════════════════════════════════════════════════════════════════
function formatSheet(sheet) {
  var lastRow = sheet.getLastRow();
  var lastCol = sheet.getLastColumn();
  if (lastRow < 1 || lastCol < 1) return;

  // Header: dark navy, white bold text, frozen, taller row
  var hdr = sheet.getRange(1, 1, 1, lastCol);
  hdr.setBackground("#1E3A5F");
  hdr.setFontColor("#FFFFFF");
  hdr.setFontWeight("bold");
  hdr.setFontSize(10);
  hdr.setHorizontalAlignment("center");
  hdr.setVerticalAlignment("middle");
  sheet.setRowHeight(1, 32);
  sheet.setFrozenRows(1);

  if (lastRow < 2) return;
  var dataRows = lastRow - 1;

  // Alternating row banding (remove old first to avoid stacking)
  sheet.getBandings().forEach(function(b) { b.remove(); });
  var banding = sheet.getRange(2, 1, dataRows, lastCol).applyRowBanding();
  banding.setFirstRowColor("#FFFFFF");
  banding.setSecondRowColor("#EBF5FB");

  // Auto-resize all columns
  for (var c = 1; c <= lastCol; c++) sheet.autoResizeColumn(c);

  // Light borders on all cells
  sheet.getRange(1, 1, lastRow, lastCol)
    .setBorder(true, true, true, true, true, true,
               "#CFCFCF", SpreadsheetApp.BorderStyle.SOLID_THIN);

  // Conditional formatting
  var headers   = sheet.getRange(1, 1, 1, lastCol).getValues()[0];
  var statusCol = headers.indexOf("Status");
  var pnlPctCol = headers.indexOf("Running P/L (%)");
  var pnlRsCol  = headers.indexOf("Running P/L (Rs)");
  var netPLCol  = headers.indexOf("Net Profit/Loss");
  var netPctCol = headers.indexOf("Net %");
  var rules     = [];

  // Status: Open → light blue | Closed → light red/pink
  if (statusCol >= 0) {
    var sr = sheet.getRange(2, statusCol + 1, dataRows, 1);
    rules.push(SpreadsheetApp.newConditionalFormatRule()
      .whenTextEqualTo("Open")
      .setBackground("#BBDEFB").setFontColor("#0D47A1").setRanges([sr]).build());
    rules.push(SpreadsheetApp.newConditionalFormatRule()
      .whenTextEqualTo("Closed")
      .setBackground("#FFCDD2").setFontColor("#B71C1C").setRanges([sr]).build());
  }

  // Running P/L % — order matters: first match wins
  if (pnlPctCol >= 0) {
    var pr = sheet.getRange(2, pnlPctCol + 1, dataRows, 1);
    rules.push(SpreadsheetApp.newConditionalFormatRule()
      .whenNumberLessThan(-7)
      .setBackground("#EF9A9A").setFontColor("#B71C1C").setRanges([pr]).build());
    rules.push(SpreadsheetApp.newConditionalFormatRule()
      .whenNumberLessThan(0)
      .setBackground("#FFE0B2").setFontColor("#E65100").setRanges([pr]).build());
    rules.push(SpreadsheetApp.newConditionalFormatRule()
      .whenNumberGreaterThan(15)
      .setBackground("#A5D6A7").setFontColor("#1B5E20").setRanges([pr]).build());
    rules.push(SpreadsheetApp.newConditionalFormatRule()
      .whenNumberGreaterThan(0)
      .setBackground("#DCEDC8").setFontColor("#33691E").setRanges([pr]).build());
  }

  // Running P/L Rs: negative → light red | positive → light green
  if (pnlRsCol >= 0) {
    var rr = sheet.getRange(2, pnlRsCol + 1, dataRows, 1);
    rules.push(SpreadsheetApp.newConditionalFormatRule()
      .whenNumberLessThan(0)
      .setBackground("#FFCDD2").setFontColor("#B71C1C").setRanges([rr]).build());
    rules.push(SpreadsheetApp.newConditionalFormatRule()
      .whenNumberGreaterThan(0)
      .setBackground("#C8E6C9").setFontColor("#1B5E20").setRanges([rr]).build());
  }

  // Net Profit/Loss: negative → light red | positive → light green
  if (netPLCol >= 0) {
    var nl = sheet.getRange(2, netPLCol + 1, dataRows, 1);
    rules.push(SpreadsheetApp.newConditionalFormatRule()
      .whenNumberLessThan(0)
      .setBackground("#FFCDD2").setFontColor("#B71C1C").setRanges([nl]).build());
    rules.push(SpreadsheetApp.newConditionalFormatRule()
      .whenNumberGreaterThan(0)
      .setBackground("#C8E6C9").setFontColor("#1B5E20").setRanges([nl]).build());
  }

  // Net %: format as percentage and color
  if (netPctCol >= 0) {
    var np = sheet.getRange(2, netPctCol + 1, dataRows, 1);
    np.setNumberFormat("0.00%");   // 0.1103 → "11.03%"
    rules.push(SpreadsheetApp.newConditionalFormatRule()
      .whenNumberLessThan(0)
      .setBackground("#FFCDD2").setFontColor("#B71C1C").setRanges([np]).build());
    rules.push(SpreadsheetApp.newConditionalFormatRule()
      .whenNumberGreaterThan(0)
      .setBackground("#C8E6C9").setFontColor("#1B5E20").setRanges([np]).build());
  }

  if (rules.length > 0) sheet.setConditionalFormatRules(rules);
}


// ════════════════════════════════════════════════════════════════════════════
//  updateSummarySheet — pivot Open vs Closed P/L summary
// ════════════════════════════════════════════════════════════════════════════
function updateSummarySheet(ss) {
  var portfolio = ss.getSheetByName("portfolio");
  if (!portfolio || portfolio.getLastRow() <= 1) return;

  var summary = ss.getSheetByName("Summary");
  if (!summary) summary = ss.insertSheet("Summary");
  summary.clearContents();
  summary.clearFormats();

  var headers     = portfolio.getRange(1, 1, 1, portfolio.getLastColumn()).getValues()[0];
  var statusCol   = headers.indexOf("Status");
  var investedCol = headers.indexOf("Total Invested");
  var runPLCol    = headers.indexOf("Running P/L (Rs)");
  var netPLCol    = headers.indexOf("Net Profit/Loss");
  var symCol      = headers.indexOf("Symbol");
  if (statusCol < 0 || investedCol < 0) return;

  var data = portfolio.getRange(2, 1, portfolio.getLastRow() - 1, portfolio.getLastColumn()).getValues();
  var groups = {};
  data.forEach(function(row) {
    var status = row[statusCol];
    if (!status) return;
    if (!groups[status]) groups[status] = { invested: 0, runPL: 0, netPL: 0, count: 0 };
    groups[status].invested += (parseFloat(row[investedCol]) || 0);
    groups[status].runPL    += (parseFloat(row[runPLCol])    || 0);
    groups[status].netPL    += (parseFloat(row[netPLCol])    || 0);
    groups[status].count    += (row[symCol] ? 1 : 0);
  });

  var hdrs = ["Status", "Total Invested", "P/L (Rs)", "P/L %", "Symbols"];
  summary.getRange(1, 1, 1, hdrs.length).setValues([hdrs]);

  var rows = [];
  var tInv = 0, tPL = 0, tCnt = 0;
  ["Closed", "Open"].forEach(function(s) {
    var g = groups[s];
    if (!g) return;
    var inv = Math.round(g.invested * 100) / 100;
    // Closed → realized Net P/L; Open → unrealized Running P/L
    var pl     = s === "Closed"
                 ? Math.round(g.netPL * 100) / 100
                 : Math.round(g.runPL * 100) / 100;
    var plPct  = inv > 0 ? Math.round(pl / inv * 100000) / 100000 : 0;
    rows.push([s, inv, pl, plPct, g.count]);
    tInv += g.invested;
    tPL  += pl;
    tCnt += g.count;
  });

  var tPLPct = tInv > 0 ? Math.round(tPL / tInv * 100000) / 100000 : 0;
  rows.push(["Grand Total",
    Math.round(tInv * 100) / 100, Math.round(tPL * 100) / 100, tPLPct, tCnt]);

  var totalRows = rows.length + 1;
  var totalCols = hdrs.length;
  summary.getRange(2, 1, rows.length, totalCols).setValues(rows);

  // Header row
  summary.getRange(1, 1, 1, totalCols)
    .setBackground("#1E3A5F").setFontColor("#FFFFFF").setFontWeight("bold")
    .setFontSize(10).setHorizontalAlignment("center").setVerticalAlignment("middle");
  summary.setRowHeight(1, 32);
  summary.setFrozenRows(1);

  // Borders
  summary.getRange(1, 1, totalRows, totalCols)
    .setBorder(true, true, true, true, true, true, "#CFCFCF", SpreadsheetApp.BorderStyle.SOLID_THIN);

  // Grand Total row
  summary.getRange(totalRows, 1, 1, totalCols)
    .setBackground("#F5F5F5").setFontColor("#1E3A5F").setFontWeight("bold");

  // Number formats
  summary.getRange(2, 2, rows.length, 2).setNumberFormat("#,##0.00");   // Invested + P/L Rs
  summary.getRange(2, 4, rows.length, 1).setNumberFormat("0.00%");      // P/L %
  summary.getRange(2, 5, rows.length, 1).setNumberFormat("0");          // Symbols

  // Status cell + row background
  var rowIdx = 2;
  ["Closed", "Open"].forEach(function(s) {
    if (!groups[s]) return;
    var bg = s === "Closed" ? "#FDECEA" : "#E8F4FD";
    var fg = s === "Closed" ? "#C62828" : "#1565C0";
    summary.getRange(rowIdx, 1).setBackground(bg).setFontColor(fg).setFontWeight("bold");
    summary.getRange(rowIdx, 2, 1, totalCols - 1).setBackground("#FAFAFA");
    rowIdx++;
  });

  // P/L value coloring — columns 3 (P/L Rs) and 4 (P/L %)
  for (var i = 2; i <= totalRows; i++) {
    [3, 4].forEach(function(col) {
      var val = summary.getRange(i, col).getValue();
      if      (val < 0) summary.getRange(i, col).setFontColor("#C62828");
      else if (val > 0) summary.getRange(i, col).setFontColor("#2E7D32");
    });
  }

  // Alignment
  summary.getRange(1, 1, totalRows, totalCols).setVerticalAlignment("middle");
  summary.getRange(2, 1, rows.length, 1).setHorizontalAlignment("center");
  summary.getRange(2, 2, rows.length, totalCols - 1).setHorizontalAlignment("right");

  for (var c = 1; c <= totalCols; c++) summary.autoResizeColumn(c);
}


// ── Manual test triggers ──────────────────────────────────────────────────────
function testSummary() {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  updateSummarySheet(ss);
}

function testFormat() {
  var ss    = SpreadsheetApp.getActiveSpreadsheet();
  var sheet = ss.getSheetByName("portfolio");
  if (sheet) formatSheet(sheet);
}
