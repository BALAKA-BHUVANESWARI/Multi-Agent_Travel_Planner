import { Bars, Card, Empty, Small, Status, Table, Tile } from "../charts.jsx";
import { PLAN_SOURCES, count, ms, percent, sourceName, when, words } from "../format.js";

const METHODS = { bm25: "BM25 word matching", meaning: "Search by meaning (local model)", both: "BM25 and meaning combined", tfidf: "TF-IDF word matching", today: "The planner’s tip search (shortened text)" };

function GuideSearch({ search }) {
  const commands = (
    <>
      <pre>{"python evals/run_retrieval_eval.py\npython evals/run_retrieval_eval.py --meaning"}</pre>
      <p className="note">Run these from the backend folder. The second needs the optional search model.</p>
    </>
  );
  if (!search) {
    return (
      <Card title="Guide search: Recall@K and MRR">
        <Empty>No saved search test yet.</Empty>
        {commands}
      </Card>
    );
  }
  const used = (m) => m.method === search.in_use;
  const found = (m, k) => <>{percent(m[`recall${k}`])} <small>{count(m[`hit${k}`])}/{count(m.questions)}</small></>;
  return (
    <>
      <Card title="Guide search: Recall@K and MRR" note="Test questions whose answer is marked in saved travel guides. Recall@K: share of questions where a passage that answers is among the first K results. MRR@5: the average of 1 ÷ the place of the first such passage, 0 when it is not in the first 5. It measures only the guide search, not the written answers, and your filters do not apply.">
        <Table caption="Recall and MRR by search method" rows={search.methods} keyOf={(m) => m.method} columns={[
          { title: "Method", show: (m) => <span className="wrapcell">{METHODS[m.method] || m.label}{used(m) && <b> · used by the chat</b>}</span> },
          { title: "Recall@1", num: true, show: (m) => found(m, 1) },
          { title: "Recall@3", num: true, show: (m) => found(m, 3) },
          { title: "Recall@5", num: true, show: (m) => found(m, 5) },
          { title: "MRR@5", num: true, show: (m) => (m.mrr == null ? "–" : m.mrr.toFixed(3)) },
          { title: "Saved", show: (m) => <>{when(m.saved)}{!m.marked_final && <small className="saved">marked not final</small>}</> },
        ]} />
        {search.methods.some((m) => !m.marked_final) && <p className="note">“Marked not final”: when that file was saved, nobody had yet checked that method’s results for correct passages that were not marked. Running the test again records the current state.</p>}
        {commands}
      </Card>
      <Card title="Saying “the guide does not say”" note="Could a score limit alone decide this? The limit was chosen on one half of the questions and tried on the other half.">
        <Table caption="Refusing by score" rows={search.methods.filter((m) => m.refusing)} keyOf={(m) => m.method} empty="The saved file has no figures for this." columns={[
          { title: "Method", show: (m) => <span className="wrapcell">{METHODS[m.method] || m.label}</span> },
          { title: "No answer in the guide: refused (right)", num: true, show: (m) => `${count(m.refusing.rightly_refused)} of ${count(m.refusing.without_answer)}` },
          { title: "Answer in the guide: refused (wrong)", num: true, show: (m) => `${count(m.refusing.wrongly_refused)} of ${count(m.refusing.with_answer)}` },
        ]} />
      </Card>
    </>
  );
}

export default function Retrieval({ data, section }) {
  if (section === "guides") return <GuideSearch search={data.guide_search} />;
  const used = data.in_plans;
  const parts = Object.entries(used.by_source).sort((a, b) => b[1] - a[1]);
  const price = (key) => Object.entries(data.prices[key]).map(([k, v]) => `${words(k)} ${v}`).join(" · ") || "–";
  return (
    <>
      <div className="tiles">
        <Tile label="Data lookups" value={count(data.total_lookups)} />
        <Tile label="Real places in finished plans" value={percent(used.real_share)} note={used.activities ? `${count(used.activities - (used.by_source.generic || 0))} of ${count(used.activities)} activities in ${count(used.plans)} plan versions` : "no finished plan yet"} />
        <Tile label="Transport prices" value={price("transport_price")} note="per plan version" />
        <Tile label="Hotel prices" value={price("hotel_price")} note="per plan version" />
      </div>

      <Card title="Where the activities in finished plans came from" note="Counted from each finished plan and each changed version of it. “Generic filler” is a suggestion that names no real place.">
        {parts.length ? (
          <Bars rows={parts.map(([k, v]) => ({ key: k, label: PLAN_SOURCES[k] || k, value: v, text: `${count(v)} (${percent(v / used.activities)})`, color: k === "generic" ? "var(--gray)" : undefined }))} />
        ) : (
          <Empty>No finished plan matches these filters.</Empty>
        )}
      </Card>

      <Card title="Each source" note="“Found nothing” means the source answered with no result, which is different from failing. “Skipped” means it was not asked, for example just after it had failed. “From cache” answers were saved earlier and used no internet.">
        <Table
          caption="Each source"
          rows={data.sources}
          keyOf={(s) => s.source}
          empty="No lookup is recorded for these filters."
          columns={[
            { title: "Source", show: (s) => sourceName(s.source) },
            { title: "Lookups", num: true, show: (s) => <>{count(s.lookups)} <Small n={s.lookups} /></> },
            { title: "Found", num: true, show: (s) => count(s.ok) },
            { title: "Found nothing", num: true, show: (s) => count(s.empty) },
            { title: "Failed", num: true, show: (s) => count(s.error) },
            { title: "Timed out", num: true, show: (s) => count(s.timeout) },
            { title: "Skipped", num: true, show: (s) => count(s.skipped) },
            { title: "From cache", num: true, show: (s) => count(s.from_cache) },
            { title: "Results each", num: true, show: (s) => s.results_per_lookup ?? "–" },
            { title: "Median", num: true, show: (s) => ms(s.median_ms) },
            { title: "p90", num: true, show: (s) => ms(s.p90_ms) },
            { title: "Slowest", num: true, show: (s) => ms(s.max_ms) },
          ]}
        />
      </Card>

      <div className="two">
        <Card title="Fallbacks used" note="Another source or an estimate was used instead.">
          <Table caption="Fallbacks used" rows={data.fallbacks} empty="None." columns={[{ title: "What happened", show: (f) => sourceName(f.what) }, { title: "Times", num: true, show: (f) => count(f.times) }]} />
        </Card>
        <Card title="Plan stopped waiting" note="The plan went on without a slow source. Its own lookup may still finish afterwards.">
          <Table caption="Plan stopped waiting" rows={data.gave_up} empty="Never." columns={[{ title: "Waiting for", show: (f) => sourceName(f.what) }, { title: "Times", num: true, show: (f) => count(f.times) }]} />
        </Card>
      </div>

      <Card title="Latest failures and timeouts">
        <Table
          caption="Latest failures and timeouts"
          rows={data.problems}
          empty="No failed or timed-out lookup for these filters."
          columns={[
            { title: "Time", show: (p) => <a href={`#traces/${p.run_id}`}>{when(p.time)}</a> },
            { title: "Source", show: (p) => sourceName(p.source) },
            { title: "Result", show: (p) => <Status value={p.status} /> },
            { title: "Why / code", show: (p) => [p.http_status && `HTTP ${p.http_status}`, words(p.error)].filter(Boolean).join(" · ") || "–" },
            { title: "Time taken", num: true, show: (p) => ms(p.duration_ms) },
          ]}
        />
      </Card>
    </>
  );
}
