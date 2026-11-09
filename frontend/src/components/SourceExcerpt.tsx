import type { ContractRequirement } from "@/types/contract";
import { evidenceParts } from "@/lib/sourceHighlight";

export function EvidenceText({
  text,
  quote = "",
  start,
  end,
}: {
  text: string;
  quote?: string;
  start?: number;
  end?: number;
}) {
  const parts = evidenceParts(text, quote, start, end);
  return (
    <>
      {parts.before}
      {parts.matched && (
        <mark className="rounded bg-yellow-200 px-1">{parts.quote}</mark>
      )}
      {parts.after}
    </>
  );
}

export default function SourceExcerpt({
  record,
}: {
  record?: ContractRequirement;
}) {
  if (!record)
    return (
      <p className="mt-2 text-xs text-gray-500">Source location unavailable.</p>
    );
  const hasOffsets =
    Number.isInteger(record.char_start) &&
    Number.isInteger(record.char_end) &&
    record.char_start! >= 0 &&
    record.char_end! >= record.char_start!;
  return (
    <details className="mt-3 rounded-lg border bg-white p-3 text-sm">
      <summary className="cursor-pointer font-medium text-blue-700">
        View extracted source
      </summary>
      <p className="mt-2 text-xs text-gray-600">
        {record.source_doc || "Unknown document"} ·{" "}
        {record.version || "Version unspecified"}
        {record.page ? ` · Page ${record.page}` : ""}
        {record.page_section ? ` · ${record.page_section}` : ""}
      </p>
      <p className="mt-1 text-xs text-gray-500">
        {hasOffsets
          ? `Document characters ${record.char_start}–${record.char_end} (end exclusive)`
          : "Document character offsets unavailable"}
      </p>
      {record.source_text !== undefined ? (
        <blockquote className="mt-3 whitespace-pre-wrap border-l-4 border-yellow-400 pl-3 text-gray-800">
          <mark className="bg-yellow-100">{record.source_text}</mark>
        </blockquote>
      ) : (
        <p className="mt-2 text-gray-500">
          Verbatim source fragment unavailable for this input.
        </p>
      )}
      <p className="mt-2 text-xs text-gray-500">
        Locations refer to extracted document text.{" "}
        {record.split
          ? "This compound requirement was split; the analysed statement restores its subject or lead-in."
          : "The highlighted fragment is the extracted requirement span."}
      </p>
    </details>
  );
}
