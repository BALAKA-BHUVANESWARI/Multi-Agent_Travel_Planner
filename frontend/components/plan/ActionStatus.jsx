// What became of the button just pressed, shown next to it: the page's main message is far above the plan.
import Banner from "../common/Banner.jsx";

export default function ActionStatus({ busy, error }) {
  return (
    <div role="status">
      {busy && <p className="muted" style={{ margin: "8px 0 0" }}>Working… please wait.</p>}
      {!busy && error && <Banner kind="bad">{error}</Banner>}
    </div>
  );
}
