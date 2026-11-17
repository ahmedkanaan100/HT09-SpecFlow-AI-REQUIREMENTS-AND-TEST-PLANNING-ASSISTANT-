// Source highlighting on the original PDF (Week 12, after the frontend test found no PDF view).
// Extraction (Ali Aljasim) gives every requirement `highlight` entries with `boxes` on each page it touches:
// [x0, top, x1, bottom] in PDF points, origin at the page's top-left. GET /api/document gives each page's
// width/height and GET /api/document/file the PDF. This file decides whether a requirement can be shown on
// the PDF and where its boxes go; components/PdfSourceView.tsx renders it with PDF.js.

import type { ContractRequirement } from "@/types/contract";
import type { SourceDocument } from "@/lib/specflowApi";

export type PdfBox = {
  left: number;
  top: number;
  width: number;
  height: number;
};

export type PdfPageHighlight = {
  page: number;
  width: number; // PDF points
  height: number;
  boxes: PdfBox[]; // PDF points, top-left origin
};

export type PdfViewState =
  | { kind: "ready"; pages: PdfPageHighlight[] }
  | { kind: "unavailable"; reason: string };

// True when the record carries PDF boxes at all, so the UI can offer "View on PDF" without a request.
export function hasPdfBoxes(record?: ContractRequirement): boolean {
  return Boolean(
    record?.highlight?.some(
      (h) => h.page !== null && Array.isArray(h.boxes) && h.boxes.length > 0,
    ),
  );
}

function isPdf(doc: SourceDocument): boolean {
  return (
    (doc.media_type ?? "").startsWith("application/pdf") ||
    doc.format === ".pdf"
  );
}

// Decide what to draw. Never draws on a document the requirement did not come from.
export function pdfViewState(
  record: ContractRequirement | undefined,
  doc: SourceDocument | undefined,
): PdfViewState {
  if (!record || !hasPdfBoxes(record))
    return {
      kind: "unavailable",
      reason:
        "This requirement has no PDF location (the source was not a PDF).",
    };
  if (!doc?.available || !doc.has_file || !doc.file_url)
    return {
      kind: "unavailable",
      reason:
        "The original PDF is not stored. Upload the document again to view it here.",
    };
  if (!isPdf(doc))
    return {
      kind: "unavailable",
      reason: `The current document (${doc.filename ?? "upload"}) is not a PDF.`,
    };
  const sameDoc =
    (record.doc_id === undefined || record.doc_id === doc.doc_id) &&
    (record.version === undefined || record.version === doc.version) &&
    (record.doc_id !== undefined || record.source_doc === doc.source_doc);
  if (!sameDoc)
    return {
      kind: "unavailable",
      reason:
        `This requirement comes from ${record.source_doc ?? "another document"} ${record.version ?? ""}, but the stored PDF is ${doc.filename ?? "a different document"} ${doc.version ?? ""}.`.replace(
          /\s+/g,
          " ",
        ),
    };
  const sizes = new Map((doc.pages ?? []).map((p) => [p.page, p]));
  const pages: PdfPageHighlight[] = [];
  for (const h of record.highlight ?? []) {
    if (h.page === null || !h.boxes?.length) continue;
    const size = sizes.get(h.page);
    if (!size?.width || !size.height)
      return {
        kind: "unavailable",
        reason: `Page ${h.page} size is missing from the stored document.`,
      };
    const boxes = h.boxes
      .filter(([x0, top, x1, bottom]) => x1 > x0 && bottom > top)
      .map(([x0, top, x1, bottom]) => ({
        left: x0,
        top,
        width: x1 - x0,
        height: bottom - top,
      }));
    const existing = pages.find((p) => p.page === h.page);
    if (existing) existing.boxes.push(...boxes);
    else
      pages.push({
        page: h.page,
        width: size.width,
        height: size.height,
        boxes,
      });
  }
  return pages.length
    ? { kind: "ready", pages }
    : {
        kind: "unavailable",
        reason: "No highlight boxes for this requirement.",
      };
}

// Points -> CSS pixels for a page drawn `renderedWidth` pixels wide, with a little padding around the glyphs.
export function scaleBox(
  box: PdfBox,
  pageWidth: number,
  renderedWidth: number,
  padding = 2,
): PdfBox {
  const k = renderedWidth / pageWidth;
  return {
    left: box.left * k - padding,
    top: box.top * k - padding,
    width: box.width * k + 2 * padding,
    height: box.height * k + 2 * padding,
  };
}
