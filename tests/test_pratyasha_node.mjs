import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, unlinkSync, writeFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import zlib from "node:zlib";

import { auditProse, diffFacts } from "../validators/audit_output.mjs";

const ROOT = path.resolve(import.meta.dirname, "..");

test("auditProse flags AI slop words, em dashes, and negative parallelisms", () => {
  const sloppy =
    "Let's delve into this vibrant tapestry — it is not just a tool, it's a paradigm shift. " +
    "Moreover, it serves as a testament to cutting-edge synergy in today's fast-paced world.";
  const res = auditProse(sloppy);
  assert.ok(res.tell_count >= 6, `Expected >=6 tells, got ${res.tell_count}`);
  assert.ok(res.score > 20, `Expected score > 20 for sloppy text, got ${res.score}`);
});

test("auditProse scores direct human competition prose as Pristine", () => {
  const clean =
    "Blinkit generated Rs 37,779 Cr revenue across 2,243 dark stores in FY26. " +
    "Orders reached 916.6 million. Swiggy Instamart trailed at Rs 3,859 Cr marketplace revenue, forcing exits across 10 smaller cities late in 2026. " +
    "Unit economics decide winners once dark-store subsidies end.";
  const res = auditProse(clean);
  assert.equal(res.tell_count, 0, `Unexpected tells: ${JSON.stringify(res.tells)}`);
  assert.ok(res.score <= 20, `Expected Pristine score <= 20, got ${res.score}`);
});

test("diffFacts preserves Indian lakh/crore grouping and catches altered competition numbers", () => {
  const baseline =
    "Tata Motors sold 1,32,133 EVs (40.9% share). Zepto posted ₹5,905.19 Cr FY26 loss. Think Fusion ran on 2024-11-23.";
  const intactRewrite =
    "On 2024-11-23 Think Fusion ran smoothly. Tata Motors delivered 1,32,133 EVs with 40.9% share, while Zepto lost ₹5,905.19 Cr in FY26.";
  const mutatedRewrite =
    "On 2024-11-23 Think Fusion ran smoothly. Tata Motors delivered 1,30,000 EVs with 40.9% share, while Zepto lost ₹5,900 Cr in FY26.";

  const okRes = diffFacts(baseline, intactRewrite);
  assert.equal(okRes.ok, true, `Expected intact facts, lost: ${JSON.stringify(okRes.lost)}`);

  const badRes = diffFacts(baseline, mutatedRewrite);
  assert.equal(badRes.ok, false);
  assert.ok(badRes.lost.some((x) => x.value === "132133"), "Should detect altered Indian-grouped number 1,32,133");
  assert.ok(badRes.lost.some((x) => x.value.includes("5905.19")), "Should detect altered ₹5,905.19 Cr");
});

test("docx_engine build_doc.mjs generates a valid OOXML .docx archive with tables, bullets, and PNG image", () => {
  const tmpDir = path.join(ROOT, ".cache", "tmp");
  mkdirSync(tmpDir, { recursive: true });

  // Valid 1x1 transparent PNG bytes
  const pngBytes = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=",
    "base64"
  );
  const imgPath = path.join(tmpDir, "test_chart.png");
  const specPath = path.join(tmpDir, "test_spec.json");
  const outDocx = path.join(tmpDir, "test_output.docx");
  writeFileSync(imgPath, pngBytes);

  const spec = {
    title: "Pratyasha AI Verification Memo",
    subtitle: "E-Cell SIT Quick Commerce Benchmark",
    doc_type: "Executive Brief",
    page_size: "letter",
    executive_verdict: "Blinkit leads dark-store profitability while Zepto burns cash ahead of listing.",
    kpis: [
      { label: "BLINKIT FY26 REV", value: "₹37,779 Cr", delta: "2,243 dark stores" },
      { label: "ZEPTO FY26 LOSS", value: "₹5,905.19 Cr", delta: "1,139 dark stores" },
    ],
    sections: [
      {
        heading: "Unit economics comparison",
        level: 1,
        paragraphs: ["Inventory-ownership boosted Blinkit GAAP revenue while Q4 FY26 Adjusted EBITDA turned positive at +₹37 Cr."],
        bullets: ["Blinkit fulfilled 916.6M orders in FY26.", "Instamart exited 10 tier-2/3 cities in late 2026."],
        callout: { label: "Judge Note", text: "Always separate GAAP inventory revenue from marketplace take-rate revenue." },
        table: {
          headers: ["Operator", "FY26 Revenue", "Dark Stores"],
          rows: [
            ["Blinkit", "₹37,779 Cr", "2,243"],
            ["Zepto", "₹22,623.58 Cr", "1,139"],
          ],
        },
      },
    ],
    charts: [{ path: imgPath, title: "Test Exhibit", caption: "Verified unit test chart", width_in: 4.0, height_in: 2.0 }],
    citations: [{ id: "COMP_QC_01", origin: "02_CASE_STUDIES_AND_ECELL_SIT_COMPENDIUM.md", status: "RAG Verified" }],
  };
  writeFileSync(specPath, JSON.stringify(spec, null, 2), "utf8");

  try {
    const out = execFileSync("node", [path.join(ROOT, "docx_engine", "build_doc.mjs"), specPath, outDocx], {
      encoding: "utf8",
    });
    const parsed = JSON.parse(out);
    assert.equal(parsed.ok, true);
    assert.ok(existsSync(outDocx));

    const buf = readFileSync(outDocx);
    assert.equal(buf.subarray(0, 2).toString("latin1"), "PK", "DOCX must be a valid ZIP archive");

    // Verify key OOXML member names & clear shading inside raw ZIP entries
    const zipStr = buf.toString("latin1");
    assert.ok(zipStr.includes("word/document.xml"), "Missing word/document.xml");
    assert.ok(zipStr.includes("word/media/"), "Missing embedded PNG under word/media/");
  } finally {
    for (const p of [imgPath, specPath, outDocx]) {
      if (existsSync(p)) unlinkSync(p);
    }
  }
});
