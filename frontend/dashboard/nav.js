// The dashboard's pages. Overview holds the ten headline measures; every other page goes deep on one topic.
// A long page is split into sections, with its own address: #agents/tools.
export const PAGES = {
  overview: { name: "Overview", what: "scorecard", periodOnly: true },
  quality: { name: "Trip quality", what: "trips" },
  retrieval: { name: "Retrieval", what: "lookups", sections: [["lookups", "Data lookups"], ["guides", "Guide search: Recall@K and MRR"]] },
  hallucinations: { name: "Hallucination checks", what: "fact_checks", sections: [["checks", "Hallucination checks"], ["faithfulness", "Answer faithfulness"]] },
  guardrails: { name: "Guardrails", what: "safety_events" },
  evaluations: { name: "Evaluations", what: "eval_results", sections: [["offline", "Offline tests"], ["live", "Live AI tests"], ["voice", "Voice test"]] },
  requests: { name: "Requests", what: "requests" },
  agents: { name: "Agents & tools", what: "agents", sections: [["agents", "Agents"], ["tools", "Tool calls"], ["recovery", "Failure and recovery"]] },
  ai: { name: "AI models & cost", what: "ai_calls", sections: [["calls", "Models and calls"], ["cost", "Cost per trip"]] },
  traces: { name: "Traces", what: "requests" },
  logs: { name: "Logs", what: "logs" },
};

export const MENU = [
  ["", ["overview"]],
  ["Quality", ["quality", "retrieval", "hallucinations", "guardrails", "evaluations"]],
  ["Speed and reliability", ["requests", "agents", "ai", "traces", "logs"]],
];

export function readRoute(hash) {
  const [asked, part = ""] = String(hash || "").replace(/^#/, "").split("/");
  const tab = Object.hasOwn(PAGES, asked) ? asked : "overview";
  const sections = PAGES[tab].sections;
  return {
    tab,
    id: tab === "traces" && /^[0-9a-f]{32}$/.test(part) ? part : "",
    section: sections ? (sections.find(([key]) => key === part) || sections[0])[0] : "",
  };
}
