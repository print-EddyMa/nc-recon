/**
 * Assessment jobs, watched for as long as the app is open. They live on the
 * server and survive its restarts, so the list is polled: 4 s while one is
 * going, 30 s otherwise so a job a colleague started still shows up.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { toast } from "sonner";
import { API_URL } from "./catalog";
import { cancelJob, jobActive, loadJobs, type Job } from "./ops";

interface Jobs {
  jobs: Job[];
  /** a job was just started here */
  started: (j: Job) => void;
  cancel: (j: Job) => Promise<void>;
  /** the area that finished last; `n` changes each time */
  done: { area: string; n: number } | null;
}
const Ctx = createContext<Jobs>({ jobs: [], started: () => {}, cancel: async () => {}, done: null });
// eslint-disable-next-line react/only-export-components
export const useJobs = () => useContext(Ctx);

const openArea = (area: string) => {
  window.location.hash = `#/ops/${area}`;
};

export function JobsProvider({ children }: { children: ReactNode }) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [done, setDone] = useState<Jobs["done"]>(null);
  const last = useRef(new Map<string, Job["status"]>());
  const mine = useRef(new Set<string>());

  const refresh = useCallback(async () => {
    if (!API_URL) return;
    let list: Job[];
    try {
      list = await loadJobs();
    } catch {
      return; // no key yet, or the service is away: keep what we have
    }
    for (const j of list) {
      const was = last.current.get(j.id);
      last.current.set(j.id, j.status);
      if (!was || was === j.status || (was !== "queued" && was !== "running")) continue;
      if (j.status === "done") {
        const here = window.location.hash;
        const own = mine.current.delete(j.id);
        const open = !here.startsWith(`#/ops/${j.area}`);
        toast.success(j.warnings?.length ? `${j.name}: assessment complete, with warnings` : `${j.name}: assessment complete`, {
          action: open ? { label: "Open", onClick: () => openArea(j.area) } : undefined,
          duration: 12_000,
        });
        setDone((d) => ({ area: j.area, n: (d?.n ?? 0) + 1 }));
        // whoever started it and is still watching the map goes straight in;
        // someone halfway through a field report does not
        if (own && /^(#\/?)?$/.test(here)) openArea(j.area);
      } else if (j.status === "failed") toast.error(`${j.name}: ${j.error ?? "assessment failed"}`);
      else if (j.status === "lost") toast.error(`${j.name}: ${j.error ?? "assessment lost"}`);
    }
    setJobs(list);
  }, []);

  const active = jobs.some(jobActive);
  useEffect(() => {
    const tick = () => void refresh();
    const first = window.setTimeout(tick, 0);
    const t = window.setInterval(tick, active ? 4000 : 30_000);
    return () => {
      window.clearTimeout(first);
      window.clearInterval(t);
    };
  }, [refresh, active]);

  const started = useCallback(
    (j: Job) => {
      mine.current.add(j.id);
      last.current.set(j.id, j.status);
      setJobs((cur) => [j, ...cur.filter((x) => x.id !== j.id)]);
      void refresh();
    },
    [refresh],
  );
  const cancel = useCallback(
    async (j: Job) => {
      try {
        await cancelJob(j.id);
        mine.current.delete(j.id);
        toast(`${j.name}: assessment cancelled`);
      } catch (e) {
        toast.error((e as Error).message);
      }
      void refresh();
    },
    [refresh],
  );
  const value = useMemo(() => ({ jobs, started, cancel, done }), [jobs, started, cancel, done]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
