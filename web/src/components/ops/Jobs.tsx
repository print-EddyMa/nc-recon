/* Assessments in progress: shown at the top of the map's panel. */
import { useEffect, useState } from "react";
import { POST_SOURCE_LABEL, ago, fmtDuration, jobActive, type Job } from "../../lib/ops";
import { Button, Icon, Spinner } from "../ui/kit";

const STEPS = ["choosing imagery", "fetching imagery", "assessing structures", "estimating people", "writing brief", "planning the response"];

const JOB_STATUS: Record<Job["status"], string> = {
  queued: "Waiting for the previous assessment",
  running: "Running",
  done: "Complete",
  failed: "Failed",
  cancelled: "Cancelled",
  lost: "Interrupted",
};
const JOB_SHOWN_FOR_S = 24 * 3600;
const CANCELLED_SHOWN_FOR_S = 10 * 60;
const DISMISSED_KEY = "terratriage:dismissedJobs";

/** Assessments in progress, and what happened to the recent ones. The list is
 * the server's, so it is the same for every analyst and after a restart. */
export function JobsPanel({
  jobs,
  onOpen,
  onCancel,
}: {
  jobs: Job[];
  onOpen: (area: string) => void;
  onCancel: (job: Job) => void;
}) {
  // re-render once a second while something runs, for the elapsed time
  const [now, setNow] = useState(() => Date.now() / 1000);
  const anyActive = jobs.some(jobActive);
  useEffect(() => {
    if (!anyActive) return;
    const t = window.setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => window.clearInterval(t);
  }, [anyActive]);
  // dismissed cards stay dismissed in this browser (the screen remounts per area)
  const [dismissed, setDismissed] = useState<Set<string>>(() => {
    try {
      return new Set(JSON.parse(localStorage.getItem(DISMISSED_KEY) ?? "[]") as string[]);
    } catch {
      return new Set();
    }
  });
  const dismiss = (id: string) =>
    setDismissed((d) => {
      const next = new Set(d).add(id);
      try {
        localStorage.setItem(DISMISSED_KEY, JSON.stringify([...next].slice(-100)));
      } catch {
        /* private window: dismissed until the next reload */
      }
      return next;
    });
  // what is running first, then the queue in the order it will run, then
  // what stopped, most recent first
  const rank = (j: Job) => (j.status === "running" ? 0 : j.status === "queued" ? 1 : 2);
  const shown = jobs
    .filter(
      (j) =>
        jobActive(j) ||
        (!dismissed.has(j.id) &&
          j.status !== "done" &&
          // a failure stays until dismissed (for a day); a cancellation was
          // someone's own choice and only needs to be seen briefly
          now - (j.finished ?? j.created) <
            (j.status === "cancelled" ? CANCELLED_SHOWN_FOR_S : JOB_SHOWN_FOR_S)),
    )
    .sort(
      (a, b) =>
        rank(a) - rank(b) ||
        (jobActive(a) ? a.created - b.created : (b.finished ?? 0) - (a.finished ?? 0)),
    );
  if (shown.length === 0) return null;
  return (
    <section className="mt-4" aria-label="Assessments in progress">
      <div className="label mb-2">In progress</div>
      <ul className="space-y-2">
        {shown.map((j) => (
          <li key={j.id}>
            <JobCard job={j} now={now} onOpen={onOpen} onCancel={onCancel} onDismiss={() => dismiss(j.id)} />
          </li>
        ))}
      </ul>
    </section>
  );
}

function JobCard({
  job,
  now,
  onOpen,
  onCancel,
  onDismiss,
}: {
  job: Job;
  now: number;
  onOpen: (area: string) => void;
  onCancel: (job: Job) => void;
  onDismiss: () => void;
}) {
  // a re-run reuses the imagery already on disk
  const steps = job.kind === "reassess" ? STEPS.slice(2) : STEPS;
  const cur = steps.indexOf(job.step);
  const done = job.status === "done";
  const active = jobActive(job);
  const stopped = !active && !done;
  const frac = done ? 1 : cur < 0 ? 0 : (cur + (job.status === "running" ? 0.5 : 0)) / steps.length;
  return (
    <div className="rounded border border-line bg-canvas p-2.5 text-[13px]">
      <div className="flex items-center gap-2">
        {active ? <Spinner className="text-accent" /> : <Icon name={stopped ? "alert" : "check"} className={`h-3.5 w-3.5 ${stopped ? "text-st-bad" : "text-st-ok"}`} />}
        <span className="flex-1 truncate font-semibold text-ink">{job.name}</span>
        {job.status === "running" && job.started != null && (
          <span className="tnum font-mono text-xs text-ink-faint">{fmtDuration(now - job.started)}</span>
        )}
      </div>
      <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-surface-2">
        <div
          className={`h-full rounded-full transition-[width] duration-500 ${stopped ? "bg-st-bad" : "bg-accent"}`}
          style={{ width: `${Math.max(4, frac * 100)}%` }}
        />
      </div>
      <div className="mt-1.5 text-xs text-ink-dim" role="status">
        {job.kind === "reassess" && "Run again · "}
        {job.status === "running" && cur >= 0 ? `${cur + 1} of ${steps.length}: ${steps[cur]}` : JOB_STATUS[job.status]}
        {job.post_source && ` · ${POST_SOURCE_LABEL[job.post_source]?.split(" (")[0] ?? job.post_source}`}
        {stopped && job.finished != null && ` · ${ago(job.finished)}`}
      </div>
      {(job.status === "failed" || job.status === "lost") && job.error && (
        <p className="mt-1.5 text-xs text-st-bad">{job.error}</p>
      )}
      {job.warnings && job.warnings.length > 0 && (
        <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-xs text-ink-dim">
          {job.warnings.map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      )}
      <div className="mt-2 flex gap-1.5">
        {active && (
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              if (
                job.status === "queued" ||
                window.confirm(`Stop the assessment "${job.name}"? What it has fetched so far is discarded.`)
              )
                onCancel(job);
            }}
          >
            Cancel
          </Button>
        )}
        {done && (
          <Button size="sm" onClick={() => onOpen(job.area)}>
            Open
          </Button>
        )}
        {stopped && (
          <Button size="sm" variant="ghost" onClick={onDismiss}>
            Dismiss
          </Button>
        )}
      </div>
    </div>
  );
}
