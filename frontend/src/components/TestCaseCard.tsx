"use client";
import { useState } from "react";
import type { TestCase } from "@/types/specflow";
import type { ContractTestCase } from "@/types/contract";
export type TestEdits = Partial<
  Pick<
    ContractTestCase,
    "status" | "title" | "preconditions" | "steps" | "expected_result"
  >
>;

export default function TestCaseCard({
  test,
  excluded = false,
  disabled = false,
  onSave,
  onEditChange,
}: {
  test: TestCase;
  excluded?: boolean;
  disabled?: boolean;
  onEditChange?: (open: boolean) => void;
  onSave?: (id: string, edits: TestEdits) => Promise<boolean>;
}) {
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(test.title ?? test.test_id);
  const [steps, setSteps] = useState((test.steps ?? [test.action]).join("\n"));
  const [preconditions, setPreconditions] = useState(
    (test.preconditions ?? []).join("\n"),
  );
  const [expected, setExpected] = useState(test.expected_result);
  const lines = (text: string) =>
    text
      .split("\n")
      .map((s) => s.trim())
      .filter(Boolean);
  return (
    <article
      data-testid="test-case"
      data-test-id={test.test_id}
      className="rounded-lg border bg-blue-50/40 p-4"
    >
      <div className="flex flex-wrap justify-between gap-2">
        <p className="font-semibold text-blue-800">{test.test_id}</p>
        <span className="text-sm font-semibold capitalize">
          Test review: {test.status ?? "pending"}
        </span>
      </div>
      {excluded && (
        <p className="mt-2 text-sm font-medium text-red-700">
          Excluded from eligible coverage: test or linked finding rejected.
        </p>
      )}
      {editing ? (
        <form
          className="mt-3 space-y-3"
          onSubmit={async (event) => {
            event.preventDefault();
            if (
              await onSave?.(test.test_id, {
                title: title.trim(),
                preconditions: lines(preconditions),
                steps: lines(steps),
                expected_result: expected.trim(),
              })
            ) {
              setEditing(false);
              onEditChange?.(false);
            }
          }}
        >
          <label className="block text-sm">
            Test title
            <input
              disabled={disabled}
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="mt-1 w-full rounded border bg-white p-2"
            />
          </label>
          <label className="block text-sm">
            Preconditions (one per line)
            <textarea
              disabled={disabled}
              value={preconditions}
              onChange={(e) => setPreconditions(e.target.value)}
              className="mt-1 w-full rounded border bg-white p-2"
            />
          </label>
          <label className="block text-sm">
            Steps (one per line)
            <textarea
              disabled={disabled}
              required
              value={steps}
              onChange={(e) => setSteps(e.target.value)}
              className="mt-1 w-full rounded border bg-white p-2"
            />
          </label>
          <label className="block text-sm">
            Expected result
            <textarea
              disabled={disabled}
              required
              value={expected}
              onChange={(e) => setExpected(e.target.value)}
              className="mt-1 w-full rounded border bg-white p-2"
            />
          </label>
          <button
            disabled={
              disabled ||
              !title.trim() ||
              !lines(steps).length ||
              !expected.trim()
            }
            className="rounded bg-blue-600 px-3 py-2 text-sm text-white disabled:opacity-50"
          >
            Save test
          </button>
          <button
            type="button"
            disabled={disabled}
            onClick={() => {
              setEditing(false);
              onEditChange?.(false);
            }}
            className="ml-3 text-sm"
          >
            Cancel
          </button>
        </form>
      ) : (
        <>
          <p className="mt-2 font-medium">{test.title}</p>
          <p className="mt-3 text-sm">
            <strong>Preconditions:</strong> {test.precondition}
          </p>
          <ol className="mt-3 list-inside list-decimal text-sm">
            {(test.steps ?? [test.action]).map((step, i) => (
              <li key={i}>{step}</li>
            ))}
          </ol>
          <p className="mt-3 text-sm">
            <strong>Expected result:</strong> {test.expected_result}
          </p>
          {test.assumptions && test.assumptions.length > 0 && (
            <div
              data-testid="test-assumptions"
              className="mt-3 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm"
            >
              <p className="text-xs font-semibold uppercase tracking-wide text-amber-800">
                {test.assumptions.length === 1
                  ? "This test assumes a value – confirm it"
                  : `This test makes ${test.assumptions.length} assumptions – confirm them`}
              </p>
              <ul className="mt-2 space-y-1 text-amber-900">
                {test.assumptions.map((assumption, index) => (
                  <li key={index} className="flex gap-2">
                    <span className="font-semibold">
                      {assumption.kind === "threshold"
                        ? "Threshold:"
                        : "Reading:"}
                    </span>
                    <span>{assumption.text}</span>
                  </li>
                ))}
              </ul>
              <p className="mt-2 text-xs text-amber-700">
                The requirement does not state this. Edit the test to use the
                agreed value, or confirm it with the requirement owner before
                approving.
              </p>
            </div>
          )}
        </>
      )}
      <p className="mt-3 text-xs text-gray-600">
        Requirement: {test.linked_requirement_id} · Finding:{" "}
        {test.linked_finding_id || "Direct requirement test"}
      </p>
      {onSave && !editing && (
        <div className="mt-3 flex flex-wrap gap-3 text-sm">
          <button
            disabled={disabled || excluded || test.status === "approved"}
            onClick={() => onSave(test.test_id, { status: "approved" })}
            className="rounded bg-green-700 px-3 py-2 text-white disabled:opacity-50"
          >
            Approve test
          </button>
          <button
            disabled={disabled}
            onClick={() => {
              setTitle(test.title ?? test.test_id);
              setSteps((test.steps ?? [test.action]).join("\n"));
              setPreconditions((test.preconditions ?? []).join("\n"));
              setExpected(test.expected_result);
              setEditing(true);
              onEditChange?.(true);
            }}
            className="rounded border px-3 py-2"
          >
            Edit test
          </button>
          <button
            disabled={disabled || test.status === "rejected"}
            onClick={() => onSave(test.test_id, { status: "not_accepted" })}
            className="rounded border px-3 py-2 text-red-700 disabled:opacity-50"
          >
            Reject test
          </button>
          <button
            disabled={disabled || test.status === "pending"}
            onClick={() => onSave(test.test_id, { status: "pending" })}
            className="rounded border px-3 py-2 disabled:opacity-50"
          >
            Reset test
          </button>
        </div>
      )}
    </article>
  );
}
