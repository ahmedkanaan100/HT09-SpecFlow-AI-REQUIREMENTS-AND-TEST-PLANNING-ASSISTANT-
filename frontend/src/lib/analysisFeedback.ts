import type { ContractWorkspace } from "../types/contract";

export function analysisGaps(workspace: ContractWorkspace) {
  const detection = workspace.checks.filter(
    (check) => check.status === "error",
  ).length;
  const generation = workspace.testgen_checks.filter(
    (check) => check.status === "error" || check.status === "partial",
  ).length;
  return {
    detection,
    generation,
    text: [
      detection > 0 ? `${detection} detection check(s) failed` : "",
      generation > 0
        ? `test generation incomplete for ${generation} requirement(s)`
        : "",
    ]
      .filter(Boolean)
      .join("; "),
  };
}
