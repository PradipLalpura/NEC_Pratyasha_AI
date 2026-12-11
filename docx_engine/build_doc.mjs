#!/usr/bin/env node
/**
 * Pratyasha AI Executive DOCX Builder (dolanmiu/docx)
 *
 * Enforces every OOXML guardrail from anthropics/skills/skills/docx/SKILL.md:
 * - Explicit Letter (12240 x 15840 DXA) or A4 (11906 x 16838 DXA) dimensions
 * - Dual table widths (columnWidths + per-cell WidthType.DXA) summing to printable width
 * - ShadingType.CLEAR everywhere (never SOLID)
 * - Numbering config with LevelFormat.BULLET (never literal bullet glyphs)
 * - PageBreak always wrapped inside a Paragraph; zero '\n' inside TextRun
 * - Explicit keepNext + before/after spacing + font on every heading level
 * - ImageRun with explicit type ('png' / 'jpg')
 *
 * Usage: node build_doc.mjs <spec.json> <output.docx>
 */

import { existsSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import {
  AlignmentType,
  BorderStyle,
  Document,
  Footer,
  Header,
  HeadingLevel,
  ImageRun,
  LevelFormat,
  Packer,
  PageBreak,
  PageNumber,
  Paragraph,
  PositionalTab,
  PositionalTabAlignment,
  PositionalTabLeader,
  PositionalTabRelativeTo,
  ShadingType,
  Table,
  TableCell,
  TableRow,
  TextRun,
  WidthType,
} from "docx";

const COLORS = {
  navy: "1B365D",
  teal: "0F766E",
  amber: "B45309",
  ink: "1E293B",
  muted: "475569",
  border: "CBD5E1",
  zebra: "F4F6F9",
  calloutBg: "F0FDFA",
  white: "FFFFFF",
};

const FONT = "Segoe UI";

function cleanLines(value) {
  return String(value ?? "")
    .replace(/[“”]/g, '"')
    .replace(/[‘’]/g, "'")
    .replace(/—/g, ", ")
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
}

function makeParagraphs(text, opts = {}) {
  const lines = cleanLines(text);
  if (!lines.length) return [];
  return lines.map(
    (line) =>
      new Paragraph({
        spacing: { before: opts.before ?? 0, after: opts.after ?? 110, line: opts.line ?? 276 },
        children: [
          new TextRun({
            text: line,
            font: FONT,
            size: opts.size ?? 21,
            color: opts.color ?? COLORS.ink,
            bold: Boolean(opts.bold),
            italics: Boolean(opts.italics),
          }),
        ],
      })
  );
}

function distributeWidths(totalDxa, colCount, ratios = null) {
  if (colCount <= 0) return [];
  if (Array.isArray(ratios) && ratios.length === colCount) {
    const sum = ratios.reduce((a, b) => a + b, 0) || colCount;
    const widths = ratios.map((r) => Math.floor((totalDxa * r) / sum));
    const diff = totalDxa - widths.reduce((a, b) => a + b, 0);
    widths[widths.length - 1] += diff;
    return widths;
  }
  const base = Math.floor(totalDxa / colCount);
  const widths = Array(colCount).fill(base);
  widths[widths.length - 1] += totalDxa - base * colCount;
  return widths;
}

function makeStyledTable(headers, rows, printableWidth, colRatios = null) {
  const colCount = headers.length;
  const colWidths = distributeWidths(printableWidth, colCount, colRatios);
  const cellBorders = {
    top: { style: BorderStyle.SINGLE, size: 4, color: COLORS.border },
    bottom: { style: BorderStyle.SINGLE, size: 4, color: COLORS.border },
    left: { style: BorderStyle.SINGLE, size: 4, color: COLORS.border },
    right: { style: BorderStyle.SINGLE, size: 4, color: COLORS.border },
  };

  const headerRow = new TableRow({
    tableHeader: true,
    cantSplit: true,
    children: headers.map((h, idx) => {
      const lines = cleanLines(h);
      return new TableCell({
        width: { size: colWidths[idx], type: WidthType.DXA },
        shading: { type: ShadingType.CLEAR, color: "auto", fill: COLORS.navy },
        borders: cellBorders,
        margins: { top: 100, bottom: 100, left: 130, right: 130 },
        children: [
          new Paragraph({
            spacing: { before: 0, after: 0 },
            children: [
              new TextRun({
                text: lines[0] || "",
                font: FONT,
                size: 19,
                bold: true,
                color: COLORS.white,
              }),
            ],
          }),
        ],
      });
    }),
  });

  const dataRows = rows.map((row, rIdx) => {
    const fill = rIdx % 2 === 1 ? COLORS.zebra : COLORS.white;
    return new TableRow({
      cantSplit: true,
      children: colWidths.map((w, cIdx) => {
        const val = Array.isArray(row) ? row[cIdx] ?? "" : "";
        const lines = cleanLines(val);
        const isNumeric = /^[-+₹$0-9.,%() ]+(Cr|Lakh|Lakhs|B|M|K|x|ms|GiB)?$/i.test(lines[0] || "");
        return new TableCell({
          width: { size: w, type: WidthType.DXA },
          shading: { type: ShadingType.CLEAR, color: "auto", fill },
          borders: cellBorders,
          margins: { top: 85, bottom: 85, left: 130, right: 130 },
          children: (lines.length ? lines : [""]).map(
            (line) =>
              new Paragraph({
                alignment: isNumeric && cIdx > 0 ? AlignmentType.RIGHT : AlignmentType.LEFT,
                spacing: { before: 0, after: 0, line: 240 },
                children: [
                  new TextRun({
                    text: line,
                    font: FONT,
                    size: 19,
                    color: COLORS.ink,
                    bold: cIdx === 0,
                  }),
                ],
              })
          ),
        });
      }),
    });
  });

  return new Table({
    width: { size: printableWidth, type: WidthType.DXA },
    columnWidths: colWidths,
    rows: [headerRow, ...dataRows],
  });
}

function makeCalloutBox(label, text, printableWidth) {
  const lines = cleanLines(text);
  if (!lines.length) return null;
  const colWidths = [printableWidth];
  return new Table({
    width: { size: printableWidth, type: WidthType.DXA },
    columnWidths: colWidths,
    rows: [
      new TableRow({
        cantSplit: true,
        children: [
          new TableCell({
            width: { size: printableWidth, type: WidthType.DXA },
            shading: { type: ShadingType.CLEAR, color: "auto", fill: COLORS.calloutBg },
            borders: {
              top: { style: BorderStyle.NONE, size: 0, color: COLORS.white },
              right: { style: BorderStyle.NONE, size: 0, color: COLORS.white },
              bottom: { style: BorderStyle.NONE, size: 0, color: COLORS.white },
              left: { style: BorderStyle.SINGLE, size: 24, color: COLORS.teal },
            },
            margins: { top: 120, bottom: 120, left: 180, right: 150 },
            children: [
              new Paragraph({
                spacing: { before: 0, after: 60 },
                children: [
                  new TextRun({
                    text: label.toUpperCase(),
                    font: FONT,
                    size: 17,
                    bold: true,
                    color: COLORS.teal,
                  }),
                ],
              }),
              ...lines.map(
                (line, idx) =>
                  new Paragraph({
                    spacing: { before: 0, after: idx === lines.length - 1 ? 0 : 80, line: 260 },
                    children: [
                      new TextRun({
                        text: line,
                        font: FONT,
                        size: 20,
                        color: COLORS.ink,
                      }),
                    ],
                  })
              ),
            ],
          }),
        ],
      }),
    ],
  });
}

function makeKpiGrid(kpis, printableWidth) {
  if (!Array.isArray(kpis) || !kpis.length) return null;
  const items = kpis.slice(0, 4);
  const colWidths = distributeWidths(printableWidth, items.length);
  return new Table({
    width: { size: printableWidth, type: WidthType.DXA },
    columnWidths: colWidths,
    rows: [
      new TableRow({
        cantSplit: true,
        children: items.map((kpi, idx) =>
          new TableCell({
            width: { size: colWidths[idx], type: WidthType.DXA },
            shading: { type: ShadingType.CLEAR, color: "auto", fill: COLORS.zebra },
            borders: {
              top: { style: BorderStyle.SINGLE, size: 12, color: COLORS.navy },
              bottom: { style: BorderStyle.SINGLE, size: 4, color: COLORS.border },
              left: { style: BorderStyle.SINGLE, size: 4, color: COLORS.border },
              right: { style: BorderStyle.SINGLE, size: 4, color: COLORS.border },
            },
            margins: { top: 100, bottom: 100, left: 120, right: 120 },
            children: [
              new Paragraph({
                spacing: { before: 0, after: 40 },
                children: [
                  new TextRun({
                    text: cleanLines(kpi.label || "METRIC")[0] || "METRIC",
                    font: FONT,
                    size: 16,
                    bold: true,
                    color: COLORS.muted,
                  }),
                ],
              }),
              new Paragraph({
                spacing: { before: 0, after: 30 },
                children: [
                  new TextRun({
                    text: cleanLines(kpi.value || "-")[0] || "-",
                    font: FONT,
                    size: 26,
                    bold: true,
                    color: COLORS.navy,
                  }),
                ],
              }),
              new Paragraph({
                spacing: { before: 0, after: 0 },
                children: [
                  new TextRun({
                    text: cleanLines(kpi.delta || "")[0] || "",
                    font: FONT,
                    size: 17,
                    color: COLORS.teal,
                  }),
                ],
              }),
            ],
          })
        ),
      }),
    ],
  });
}

function buildDocument(spec) {
  const isA4 = String(spec.page_size || "letter").toLowerCase() === "a4";
  const pageWidth = isA4 ? 11906 : 12240;
  const pageHeight = isA4 ? 16838 : 15840;
  const margin = 1080; // 0.75 in
  const printableWidth = pageWidth - margin * 2;

  const meta = spec.metadata || {};
  const titleText = cleanLines(spec.title || "Pratyasha AI Executive Brief")[0];
  const subtitleText = cleanLines(spec.subtitle || "E-Cell SIT & NEC Strategy Analysis")[0];
  const docDate = cleanLines(meta.date || new Date().toISOString().slice(0, 10))[0];
  const orgLabel = cleanLines(meta.organization || "Pratyasha AI | E-Cell SIT")[0];

  const children = [];

  // Top Masthead Rule & Title
  children.push(
    new Paragraph({
      spacing: { before: 0, after: 60 },
      border: { bottom: { style: BorderStyle.SINGLE, size: 18, color: COLORS.navy, space: 6 } },
      children: [
        new TextRun({
          text: `${orgLabel.toUpperCase()}  |  ${cleanLines(spec.doc_type || "EXECUTIVE BRIEF")[0].toUpperCase()}`,
          font: FONT,
          size: 18,
          bold: true,
          color: COLORS.teal,
        }),
        new TextRun({
          children: [
            new PositionalTab({
              alignment: PositionalTabAlignment.RIGHT,
              relativeTo: PositionalTabRelativeTo.MARGIN,
              leader: PositionalTabLeader.NONE,
            }),
            docDate,
          ],
          font: FONT,
          size: 18,
          color: COLORS.muted,
        }),
      ],
    })
  );

  children.push(
    new Paragraph({
      heading: HeadingLevel.TITLE,
      spacing: { before: 160, after: 80 },
      children: [new TextRun({ text: titleText, font: FONT, size: 42, bold: true, color: COLORS.navy })],
    })
  );

  children.push(
    new Paragraph({
      spacing: { before: 0, after: 180 },
      children: [new TextRun({ text: subtitleText, font: FONT, size: 22, color: COLORS.muted })],
    })
  );

  // KPI Grid
  const kpiTable = makeKpiGrid(spec.kpis, printableWidth);
  if (kpiTable) {
    children.push(kpiTable);
    children.push(new Paragraph({ spacing: { before: 0, after: 160 }, children: [] }));
  }

  // Executive Verdict Callout
  if (spec.executive_verdict) {
    const box = makeCalloutBox("Executive Verdict", spec.executive_verdict, printableWidth);
    if (box) {
      children.push(box);
      children.push(new Paragraph({ spacing: { before: 0, after: 160 }, children: [] }));
    }
  }

  // Sections
  for (const sec of spec.sections || []) {
    const level = Number(sec.level) === 2 ? HeadingLevel.HEADING_2 : HeadingLevel.HEADING_1;
    const hText = cleanLines(sec.heading || "Analysis")[0];
    if (hText) {
      children.push(
        new Paragraph({
          heading: level,
          keepNext: true,
          spacing: { before: level === HeadingLevel.HEADING_1 ? 240 : 180, after: 90 },
          children: [
            new TextRun({
              text: hText,
              font: FONT,
              size: level === HeadingLevel.HEADING_1 ? 28 : 23,
              bold: true,
              color: level === HeadingLevel.HEADING_1 ? COLORS.navy : COLORS.teal,
            }),
          ],
        })
      );
    }

    for (const para of sec.paragraphs || []) {
      children.push(...makeParagraphs(para));
    }

    for (const b of sec.bullets || []) {
      for (const line of cleanLines(b)) {
        children.push(
          new Paragraph({
            numbering: { reference: "pratyasha-bullets", level: 0 },
            spacing: { before: 0, after: 80, line: 264 },
            children: [new TextRun({ text: line, font: FONT, size: 20, color: COLORS.ink })],
          })
        );
      }
    }

    if (sec.callout) {
      const box = makeCalloutBox(sec.callout.label || "Key Note", sec.callout.text || "", printableWidth);
      if (box) {
        children.push(new Paragraph({ spacing: { before: 40, after: 40 }, children: [] }));
        children.push(box);
        children.push(new Paragraph({ spacing: { before: 0, after: 120 }, children: [] }));
      }
    }

    if (sec.table && Array.isArray(sec.table.headers) && Array.isArray(sec.table.rows)) {
      children.push(makeStyledTable(sec.table.headers, sec.table.rows, printableWidth, sec.table.ratios));
      children.push(new Paragraph({ spacing: { before: 0, after: 140 }, children: [] }));
    }

    if (sec.page_break_after) {
      children.push(new Paragraph({ children: [new PageBreak()] }));
    }
  }

  // Embedded Matplotlib Charts
  for (const ch of spec.charts || []) {
    if (!ch.path || !existsSync(ch.path)) continue;
    const ext = path.extname(ch.path).toLowerCase().replace(".", "");
    const imgType = ext === "jpeg" || ext === "jpg" ? "jpg" : "png";
    const imgData = readFileSync(ch.path);
    const widthPx = Math.round((ch.width_in || 6.3) * 96);
    const heightPx = Math.round((ch.height_in || 3.4) * 96);

    if (ch.title) {
      children.push(
        new Paragraph({
          heading: HeadingLevel.HEADING_2,
          keepNext: true,
          spacing: { before: 200, after: 80 },
          children: [new TextRun({ text: cleanLines(ch.title)[0], font: FONT, size: 23, bold: true, color: COLORS.teal })],
        })
      );
    }
    children.push(
      new Paragraph({
        alignment: AlignmentType.CENTER,
        spacing: { before: 60, after: 60 },
        children: [
          new ImageRun({
            type: imgType,
            data: imgData,
            transformation: { width: widthPx, height: heightPx },
          }),
        ],
      })
    );
    if (ch.caption) {
      children.push(
        new Paragraph({
          alignment: AlignmentType.CENTER,
          spacing: { before: 0, after: 140 },
          children: [new TextRun({ text: cleanLines(ch.caption)[0], font: FONT, size: 17, italics: true, color: COLORS.muted })],
        })
      );
    }
  }

  // Citations & Verification Ledger
  if (Array.isArray(spec.citations) && spec.citations.length) {
    children.push(
      new Paragraph({
        heading: HeadingLevel.HEADING_1,
        keepNext: true,
        spacing: { before: 240, after: 90 },
        children: [new TextRun({ text: "Source & Assumption Verification Ledger", font: FONT, size: 28, bold: true, color: COLORS.navy })],
      })
    );
    const citRows = spec.citations.map((c) => [c.id || "SOURCE", c.origin || "-", c.status || "RAG Verified"]);
    children.push(makeStyledTable(["Reference ID", "Origin / Exhibit", "Verification Status"], citRows, printableWidth, [25, 55, 20]));
  }

  return new Document({
    creator: "Pratyasha AI Workbench",
    title: titleText,
    description: subtitleText,
    styles: {
      default: {
        document: {
          run: { font: FONT, size: 21, color: COLORS.ink },
          paragraph: { spacing: { before: 0, after: 110, line: 276 } },
        },
        title: {
          run: { font: FONT, size: 42, bold: true, color: COLORS.navy },
          paragraph: { spacing: { before: 160, after: 80 }, keepNext: true },
        },
        heading1: {
          run: { font: FONT, size: 28, bold: true, color: COLORS.navy },
          paragraph: { spacing: { before: 240, after: 90 }, keepNext: true },
        },
        heading2: {
          run: { font: FONT, size: 23, bold: true, color: COLORS.teal },
          paragraph: { spacing: { before: 180, after: 75 }, keepNext: true },
        },
        heading3: {
          run: { font: FONT, size: 21, bold: true, color: COLORS.ink },
          paragraph: { spacing: { before: 140, after: 60 }, keepNext: true },
        },
      },
    },
    numbering: {
      config: [
        {
          reference: "pratyasha-bullets",
          levels: [
            {
              level: 0,
              format: LevelFormat.BULLET,
              text: "\u2022",
              alignment: AlignmentType.LEFT,
              style: { paragraph: { indent: { left: 420, hanging: 220 } } },
            },
          ],
        },
      ],
    },
    sections: [
      {
        properties: {
          page: {
            size: { width: pageWidth, height: pageHeight },
            margin: { top: margin, right: margin, bottom: margin, left: margin },
          },
        },
        headers: {
          default: new Header({
            children: [
              new Paragraph({
                spacing: { before: 0, after: 0 },
                children: [
                  new TextRun({ text: "Pratyasha AI | E-Cell SIT Competition Workbench", font: FONT, size: 16, color: COLORS.muted }),
                  new TextRun({
                    children: [
                      new PositionalTab({
                        alignment: PositionalTabAlignment.RIGHT,
                        relativeTo: PositionalTabRelativeTo.MARGIN,
                        leader: PositionalTabLeader.NONE,
                      }),
                      titleText.slice(0, 48),
                    ],
                    font: FONT,
                    size: 16,
                    color: COLORS.muted,
                  }),
                ],
              }),
            ],
          }),
        },
        footers: {
          default: new Footer({
            children: [
              new Paragraph({
                spacing: { before: 0, after: 0 },
                children: [
                  new TextRun({ text: "Generated locally by Pratyasha AI", font: FONT, size: 16, color: COLORS.muted }),
                  new TextRun({
                    children: [
                      new PositionalTab({
                        alignment: PositionalTabAlignment.RIGHT,
                        relativeTo: PositionalTabRelativeTo.MARGIN,
                        leader: PositionalTabLeader.NONE,
                      }),
                      "Page ",
                      PageNumber.CURRENT,
                      " of ",
                      PageNumber.TOTAL_PAGES,
                    ],
                    font: FONT,
                    size: 16,
                    color: COLORS.muted,
                  }),
                ],
              }),
            ],
          }),
        },
        children,
      },
    ],
  });
}

async function main() {
  const [specPath, outPath] = process.argv.slice(2);
  if (!specPath || !outPath) {
    console.error("Usage: node build_doc.mjs <spec.json> <output.docx>");
    process.exit(2);
  }
  const spec = JSON.parse(readFileSync(specPath, "utf8"));
  const doc = buildDocument(spec);
  const buffer = await Packer.toBuffer(doc);
  writeFileSync(outPath, buffer);
  console.log(JSON.stringify({ ok: true, output: outPath, bytes: buffer.length }));
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
