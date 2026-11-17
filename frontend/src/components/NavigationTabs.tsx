"use client";

import type { Tab } from "@/types/specflow";

type NavigationTabsProps = {
  activeTab: Tab;
  navigationLocked?: boolean;
  onTabChange: (tab: Tab) => void;
};

const tabs: { id: Tab; label: string }[] = [
  {
    id: "upload",
    label: "Upload Document",
  },
  {
    id: "requirements",
    label: "Requirements",
  },
  {
    id: "findings",
    label: "Findings & Review",
  },
  {
    id: "traceability",
    label: "Traceability",
  },
  // Week 12 (Amyn): what each analysis did, stage by stage, and the read-only assistant.
  {
    id: "runs",
    label: "Live Runs",
  },
  {
    id: "assistant",
    label: "Assistant",
  },
];

export default function NavigationTabs({
  activeTab,
  navigationLocked,
  onTabChange,
}: NavigationTabsProps) {
  return (
    <nav className="flex flex-wrap gap-3 border-b pb-4">
      {tabs.map((tab) => (
        <button
          key={tab.id}
          disabled={navigationLocked && tab.id !== activeTab}
          aria-current={activeTab === tab.id ? "page" : undefined}
          onClick={() => onTabChange(tab.id)}
          className={`rounded-lg px-4 py-2 text-sm font-medium disabled:opacity-50 ${
            activeTab === tab.id
              ? "bg-blue-600 text-white"
              : "text-gray-600 hover:bg-gray-100"
          }`}
        >
          {tab.label}
        </button>
      ))}
    </nav>
  );
}
