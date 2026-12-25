import { Suspense, lazy, useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { Toaster } from "sonner";
import ErrorBoundary from "./components/ErrorBoundary";
import { OfflineButton } from "./components/ops/SystemPanels";
import { Menu } from "./components/shell/Menu";
import { Search } from "./components/shell/Search";
import { Empty, Icon } from "./components/ui/kit";
import { Mark } from "./components/ui/Mark";
import { API_URL } from "./lib/catalog";
import type { Hit, Spot } from "./lib/find";
import { JobsProvider } from "./lib/jobs";
import { useOffline } from "./lib/offline";
import { DISCLAIMER } from "./lib/ops";
import { assessFromHomePage, pendingAssess, startAssess } from "./lib/suggest";
import type { HomeView } from "./screens/Home";

// NC Recon, operational build. Two places to be: the map (live conditions,
// past disasters, assessed areas, all reached from one search) and Field.
// Everything else is in one menu at the top right.
const Ops = lazy(() => import("./screens/Ops"));
const Home = lazy(() => import("./screens/Home"));
const Help = lazy(() => import("./screens/Help"));
const Verify = lazy(() => import("./screens/Verify"));
const Field = lazy(() => import("./screens/Field"));
const County = lazy(() => import("./screens/County"));
const Count = lazy(() => import("./screens/Count"));
const Record = lazy(() => import("./screens/Record"));
const Check = lazy(() => import("./screens/Check"));
const IndexPage = lazy(() => import("./screens/IndexPage"));
const Sources = lazy(() => import("./screens/Sources"));

type Route =
  | { screen: "map"; view: HomeView }
  | { screen: "ops"; area: string; tab?: string }
  | { screen: "count"; id?: string; area?: string }
  | { screen: "field"; join?: { id: string; crew: number } }
  | { screen: "new" | "verify" | "help" | "sources" | "missing" }
  | { screen: "county"; fips?: string };

/** Pages for the public and for owners: no operator chrome around them. */
function publicPage(): { kind: "record"; token: string } | { kind: "check" | "index" } | null {
  const h = window.location.hash;
  const r = h.match(/^#\/record\/([A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)$/);
  if (r) return { kind: "record", token: r[1] };
  if (h.startsWith("#/check")) return { kind: "check" };
  if (h.startsWith("#/index")) return { kind: "index" };
  return null;
}

const decode = (x: string) => {
  try {
    return decodeURIComponent(x);
  } catch {
    return "";
  }
};

function parseHash(): Route {
  const h = window.location.hash;
  let m = h.match(/^#\/ops\/([a-z0-9_]{1,40})(?:\/([a-z]{1,20}))?$/);
  if (m) return { screen: "ops", area: m[1], tab: m[2] };
  m = h.match(/^#\/disaster\/(\d{1,4})$/);
  if (m) return { screen: "map", view: { kind: "disaster", id: Number(m[1]) } };
  m = h.match(/^#\/in\/(37\d{3})$/);
  if (m) return { screen: "map", view: { kind: "county", fips: m[1] } };
  m = h.match(/^#\/at\/(-?\d{1,2}(?:\.\d+)?),(-?\d{1,3}(?:\.\d+)?)(?:\/(.{0,400}))?$/);
  if (m) return { screen: "map", view: { kind: "at", lat: Number(m[1]), lon: Number(m[2]), name: decode(m[3] ?? "").slice(0, 120) } };
  m = h.match(/^#\/county(?:\/(\d{5}))?$/);
  if (m) return { screen: "county", fips: m[1] };
  m = h.match(/^#\/count(?:\/([0-9a-f]{32})|\/in\/([a-z0-9_]{1,40}))?$/);
  if (m) return { screen: "count", id: m[1], area: m[2] };
  m = h.match(/^#\/field\/([0-9a-f]{32})\/(\d{1,2})$/);
  if (m) return { screen: "field", join: { id: m[1], crew: Number(m[2]) } };
  if (h.startsWith("#/field")) return { screen: "field" };
  for (const s of ["new", "verify", "help", "sources"] as const) if (h.startsWith(`#/${s}`)) return { screen: s };
  // #/conditions was its own screen until December 2026; it is the map now
  if (/^(#\/?|#main|#\/ops\/?|#\/conditions.*)?$/.test(h)) return { screen: "map", view: { kind: "now" } };
  return { screen: "missing" };
}

export default function App() {
  const [page, setPage] = useState(publicPage);
  useEffect(() => {
    const onHash = () => setPage(publicPage());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  if (page)
    return (
      <Suspense fallback={<div className="grid h-full place-items-center text-sm text-ink-dim">Loading…</div>}>
        <ErrorBoundary label="This page">
          {page.kind === "record" ? (
            <Record key={page.token} token={page.token} />
          ) : page.kind === "index" ? (
            <IndexPage />
          ) : (
            <Check />
          )}
        </ErrorBoundary>
      </Suspense>
    );
  return <Console />;
}

function Console() {
  const [route, setRoute] = useState(parseHash);
  // something found by the search that is on the map but has no page
  const [spot, setSpot] = useState<Spot | null>(null);
  const spotUsed = useCallback(() => setSpot(null), []);
  // undefined until the server says, so no live feed is asked for from an
  // offline laptop
  const off = useOffline();
  const offline = !!off?.offline;

  useEffect(() => {
    const onHash = () => setRoute(parseHash());
    window.addEventListener("hashchange", onHash);
    // a storm pressed on the home page opens the form, filled in
    if (/^(#\/?)?$/.test(window.location.hash)) assessFromHomePage();
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (e.key !== "n" || e.metaKey || e.ctrlKey || e.altKey || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName)) return;
      if (!API_URL || offline || window.location.hash.startsWith("#/new")) return;
      e.preventDefault();
      startAssess();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [offline]);

  const pick = useCallback((h: Hit) => {
    if (h.spot) {
      setSpot(h.spot);
      window.location.hash = "#/";
    } else if (h.hash) window.location.hash = h.hash;
  }, []);
  const openArea = useCallback((a: string | null) => {
    window.location.hash = a ? `#/ops/${a}` : "#/";
  }, []);
  // the same view keeps its identity between renders
  const viewKey = route.screen === "map" ? JSON.stringify(route.view) : "";
  const view = useMemo(() => (viewKey ? (JSON.parse(viewKey) as HomeView) : null), [viewKey]);

  const onMap = route.screen === "map" || route.screen === "ops" || route.screen === "new" || route.screen === "count";
  const tab = (href: string, label: string, on: boolean) => (
    <a
      href={href}
      aria-current={on ? "page" : undefined}
      className={`relative inline-flex h-full items-center px-2.5 text-[15px] sm:px-3 ${on ? "font-semibold text-ink" : "text-ink-dim hover:text-ink"}`}
    >
      {label}
      {on && <span className="absolute inset-x-2.5 bottom-0 h-0.5 bg-accent sm:inset-x-3" aria-hidden />}
    </a>
  );

  return (
    <JobsProvider>
      <a href="#main" className="skip-link">
        Skip to content
      </a>
      <Toaster
        position="bottom-right"
        offset={40}
        toastOptions={{
          style: {
            background: "rgb(var(--surface))",
            border: "1px solid rgb(var(--line-strong))",
            color: "rgb(var(--ink))",
            fontFamily: '"Public Sans Variable", ui-sans-serif, system-ui, sans-serif',
            fontSize: "13px",
            borderRadius: "6px",
          },
        }}
      />
      <div className="flex h-full flex-col">
        <header className="shrink-0 border-b border-line bg-surface">
          <div className="flex h-14 items-center gap-2 px-3 sm:gap-4 sm:px-4">
            <a href="#/" className="flex items-center gap-2 rounded text-ink" aria-label="NC Recon, the map">
              <Mark className="h-[22px] w-auto shrink-0" />
              <span className="title-display text-[18px] sm:text-[19px]">NC Recon</span>
            </a>
            <nav aria-label="Main" className="flex h-full items-stretch">
              {tab("#/", "Map", onMap)}
              {tab("#/field", "Field", route.screen === "field")}
            </nav>
            <Search live={!offline} onPick={pick} className="hidden max-w-[560px] flex-1 md:block" />
            <div className="ml-auto flex items-center gap-1">
              <OfflineButton />
              <Menu />
            </div>
          </div>
          {onMap && (
            <div className="px-3 pb-2.5 md:hidden">
              <Search live={!offline} onPick={pick} />
            </div>
          )}
        </header>

        <main id="main" className="relative min-h-0 flex-1 overflow-hidden">
          <Suspense fallback={<Loading />}>
            {route.screen === "map" && view && (
              <ErrorBoundary label="The map">
                {off === undefined ? <Loading /> : <Home view={view} spot={spot} onSpotUsed={spotUsed} offline={offline} />}
              </ErrorBoundary>
            )}
            {route.screen === "ops" && (
              <ErrorBoundary label="The assessment view">
                <Ops key={route.area} areaId={route.area} startTab={route.tab} onPickArea={openArea} />
              </ErrorBoundary>
            )}
            {route.screen === "new" && (
              <ErrorBoundary label="The assessment form">
                <Ops key={`new-${pendingAssess().n}`} areaId={null} onPickArea={openArea} />
              </ErrorBoundary>
            )}
            {route.screen === "field" && page("Field", <Field key={route.join ? `${route.join.id}/${route.join.crew}` : "field"} join={route.join} />)}
            {route.screen === "county" && page("County", <County key={route.fips ?? "county"} startFips={route.fips} />)}
            {route.screen === "count" && page("Count", <Count key={route.id ?? route.area ?? "count"} id={route.id} area={route.area} />)}
            {route.screen === "verify" && page("Verify", <Verify />)}
            {route.screen === "sources" && page("Sources", <Sources />)}
            {route.screen === "help" && page("Help", <Help />)}
            {route.screen === "missing" && (
              <div className="mx-auto max-w-md px-4 py-16">
                <Empty icon="search" title="That page is not here">
                  <p>The link may be old or cut short.</p>
                  <p className="mt-3">
                    <a className="font-medium text-accent hover:underline" href="#/">
                      Open the map
                    </a>
                  </p>
                </Empty>
              </div>
            )}
          </Suspense>
        </main>

        <footer
          role="note"
          className="flex min-h-6 shrink-0 items-center gap-x-4 border-t border-line bg-surface px-3 py-0.5 text-[12px] text-ink-dim md:min-h-7 md:px-4 md:py-1"
        >
          <Disclaimer />
          {!API_URL && (
            <span className="ml-auto hidden shrink-0 items-center gap-1.5 md:inline-flex">
              <span className="h-1.5 w-1.5 rounded-full bg-st-unknown" aria-hidden />
              No assessment service connected
            </span>
          )}
        </footer>
      </div>
    </JobsProvider>
  );
}

const Loading = () => <div className="grid h-full place-items-center text-sm text-ink-dim">Loading…</div>;
const page = (label: string, el: ReactNode) => <ErrorBoundary label={label}>{el}</ErrorBoundary>;

/** The standing disclaimer, always one quiet line; the full text is a tap away. */
function Disclaimer() {
  const [open, setOpen] = useState(false);
  return (
    <button
      className="inline-flex min-w-0 items-start gap-1.5 text-left text-ink-dim hover:text-ink"
      onClick={() => setOpen((v) => !v)}
      aria-expanded={open}
      title={DISCLAIMER}
    >
      <Icon name="shield" className="mt-0.5 h-3.5 w-3.5 shrink-0 text-st-warn" />
      <span className={open ? "" : "truncate"}>{open ? DISCLAIMER : "Decision support, not an official damage assessment"}</span>
    </button>
  );
}
