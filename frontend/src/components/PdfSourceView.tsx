"use client";

// Shows a requirement where it sits in the original PDF: PDF.js renders each page the requirement touches and
// the extraction's highlight boxes are drawn over it. Mounted only when the reviewer opens "View on PDF".

import { useEffect, useRef, useState } from "react";
import type { PDFDocumentProxy } from "pdfjs-dist";
import type { ContractRequirement } from "@/types/contract";
import {
  fetchSourceDocument,
  sourceDocumentFileUrl,
  type SourceDocument,
} from "@/lib/specflowApi";
import {
  pdfViewState,
  scaleBox,
  type PdfPageHighlight,
  type PdfViewState,
} from "@/lib/pdfHighlight";

type PdfJs = typeof import("pdfjs-dist");

let pdfjsPromise: Promise<PdfJs> | null = null;
function loadPdfJs(): Promise<PdfJs> {
  // Browser only (PDF.js needs DOM and a worker); loaded on first use so it never runs during SSR.
  pdfjsPromise ??= import("pdfjs-dist").then((pdfjs) => {
    if (!pdfjs.GlobalWorkerOptions.workerPort) {
      pdfjs.GlobalWorkerOptions.workerPort = new Worker(
        new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url),
        { type: "module" },
      );
    }
    return pdfjs;
  });
  return pdfjsPromise;
}

// One open PDF at a time: the URL carries the file hash, so a new upload loads a new document.
type LoadingTask = ReturnType<PdfJs["getDocument"]>;
let cached: {
  url: string;
  task: Promise<LoadingTask>;
  doc: Promise<PDFDocumentProxy>;
} | null = null;
function openPdf(url: string): Promise<PDFDocumentProxy> {
  if (cached?.url === url) return cached.doc;
  const previous = cached;
  const task = loadPdfJs().then((pdfjs) => pdfjs.getDocument({ url }));
  const doc = task.then((t) => t.promise);
  doc.catch(() => {
    if (cached?.url === url) cached = null; // let the reviewer retry
  });
  cached = { url, task, doc };
  previous?.task.then((t) => t.destroy()).catch(() => undefined);
  return doc;
}

const MAX_WIDTH = 760;

function PdfPage({
  url,
  highlight,
  filename,
  requirementId,
  width,
  onRendered,
}: {
  url: string;
  highlight: PdfPageHighlight;
  filename: string;
  requirementId: string;
  width: number;
  onRendered: (firstBox: HTMLElement | null) => void;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const firstBoxRef = useRef<HTMLDivElement>(null);
  // Which render finished (or failed); anything else means the current one is still in progress.
  const [result, setResult] = useState<{ key: string; error?: string } | null>(
    null,
  );
  const height = Math.round((width * highlight.height) / highlight.width);
  const renderKey = `${url}|${highlight.page}|${width}`;
  const loading = result?.key !== renderKey;
  const failed = !loading ? result?.error : undefined;

  useEffect(() => {
    let cancelled = false;
    let task: { cancel: () => void; promise: Promise<void> } | null = null;
    openPdf(url)
      .then((pdf) => pdf.getPage(highlight.page))
      .then((page) => {
        const canvas = canvasRef.current;
        if (cancelled || !canvas) return;
        const scale = width / page.getViewport({ scale: 1 }).width;
        const ratio = window.devicePixelRatio || 1;
        const viewport = page.getViewport({ scale: scale * ratio });
        canvas.width = Math.floor(viewport.width);
        canvas.height = Math.floor(viewport.height);
        task = page.render({ canvas, viewport });
        return task.promise;
      })
      .then(() => {
        if (cancelled) return;
        setResult({ key: renderKey });
        onRendered(firstBoxRef.current);
      })
      .catch((err: unknown) => {
        if (
          cancelled ||
          (err as { name?: string })?.name === "RenderingCancelledException"
        )
          return;
        setResult({
          key: renderKey,
          error: err instanceof Error ? err.message : String(err),
        });
      });
    return () => {
      cancelled = true;
      task?.cancel();
    };
    // renderKey covers url, page and width; onRendered only scrolls once
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [renderKey]);

  return (
    <figure
      className="mx-auto mt-3"
      style={{ width }}
      data-pdf-page={highlight.page}
    >
      <figcaption className="mb-1 text-xs font-medium text-gray-600">
        Page {highlight.page}
        {loading && " · rendering…"}
      </figcaption>
      <div
        className="relative overflow-hidden rounded border border-gray-300 bg-white shadow-sm"
        style={{ width, height }}
      >
        <canvas
          ref={canvasRef}
          style={{ width, height }}
          role="img"
          aria-label={`Page ${highlight.page} of ${filename}, ${requirementId} highlighted`}
        />
        {highlight.boxes.map((box, i) => {
          const r = scaleBox(box, highlight.width, width);
          return (
            <div
              key={i}
              ref={i === 0 ? firstBoxRef : undefined}
              data-testid="pdf-highlight-box"
              className="pointer-events-none absolute rounded-sm bg-yellow-300/40 ring-2 ring-yellow-500"
              style={{
                left: r.left,
                top: r.top,
                width: r.width,
                height: r.height,
              }}
            />
          );
        })}
      </div>
      {failed && (
        <p className="mt-2 text-xs text-red-700" role="alert">
          Could not render page {highlight.page}: {failed}
        </p>
      )}
    </figure>
  );
}

export default function PdfSourceView({
  record,
}: {
  record: ContractRequirement;
}) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const [doc, setDoc] = useState<SourceDocument | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [width, setWidth] = useState(0);
  const scrolled = useRef(false);

  useEffect(() => {
    let cancelled = false;
    fetchSourceDocument(false)
      .then((d) => !cancelled && setDoc(d))
      .catch(
        (e: unknown) =>
          !cancelled && setError(e instanceof Error ? e.message : String(e)),
      );
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const measure = () =>
      setWidth(Math.min(MAX_WIDTH, Math.floor(el.clientWidth - 24)));
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [doc]);

  const view: PdfViewState | null = doc ? pdfViewState(record, doc) : null;
  const url = doc ? sourceDocumentFileUrl(doc) : null;

  // Bring the first highlighted line into view inside the panel (not the whole page).
  const onRendered = (box: HTMLElement | null) => {
    const panel = scrollRef.current;
    if (scrolled.current || !box || !panel) return;
    scrolled.current = true;
    const top =
      box.getBoundingClientRect().top -
      panel.getBoundingClientRect().top +
      panel.scrollTop;
    panel.scrollTop = Math.max(0, top - panel.clientHeight / 3);
  };

  if (error)
    return (
      <p className="mt-2 text-xs text-red-700" role="alert">
        Could not load the source document: {error}
      </p>
    );
  if (!view)
    return (
      <p className="mt-2 text-xs text-gray-500">Loading the source document…</p>
    );
  if (view.kind === "unavailable")
    return <p className="mt-2 text-xs text-gray-500">{view.reason}</p>;

  return (
    <div className="mt-2">
      <p className="text-xs text-gray-600">
        {doc?.filename} · {doc?.version} · highlighted on{" "}
        {view.pages.length === 1
          ? `page ${view.pages[0].page}`
          : `pages ${view.pages.map((p) => p.page).join(", ")}`}
        {url && (
          <>
            {" · "}
            <a
              className="text-blue-700 underline"
              href={`${url}#page=${view.pages[0].page}`}
              target="_blank"
              rel="noreferrer"
            >
              Open PDF
            </a>
          </>
        )}
      </p>
      <div
        ref={scrollRef}
        className="mt-2 max-h-[520px] overflow-auto rounded-lg border bg-gray-100 px-3 pb-3"
        data-testid="pdf-source-view"
      >
        {url &&
          width > 0 &&
          view.pages.map((p) => (
            <PdfPage
              key={`${url}-${p.page}`}
              url={url}
              highlight={p}
              filename={doc?.filename ?? "the document"}
              requirementId={record.requirement_id}
              width={width}
              onRendered={onRendered}
            />
          ))}
      </div>
    </div>
  );
}

// "View on PDF", next to "View extracted source". The viewer (and PDF.js) loads only when opened.
export function PdfSourceDetails({ record }: { record: ContractRequirement }) {
  const [open, setOpen] = useState(false);
  return (
    <details
      data-tour="pdf-view"
      data-requirement-id={record.requirement_id}
      className="mt-2 rounded-lg border bg-white p-3 text-sm"
      onToggle={(e) => setOpen((e.currentTarget as HTMLDetailsElement).open)}
    >
      <summary className="cursor-pointer font-medium text-blue-700">
        View on PDF
      </summary>
      {open && <PdfSourceView record={record} />}
    </details>
  );
}
