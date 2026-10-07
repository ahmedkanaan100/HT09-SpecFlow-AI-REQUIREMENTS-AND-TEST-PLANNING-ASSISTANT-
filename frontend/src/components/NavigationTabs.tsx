"use client";

import type { Tab } from "@/types/specflow";

type NavigationTabsProps = {
  activeTab: Tab;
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
];

export default function NavigationTabs({
  activeTab,
  onTabChange,
}: NavigationTabsProps) {
  return (
    <nav className="flex flex-wrap gap-3 border-b pb-4">
      {tabs.map((tab) => (
        <button
          key={tab.id}
          onClick={() => onTabChange(tab.id)}
          className={`rounded-lg px-4 py-2 text-sm font-medium ${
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