import { Suspense, lazy, useCallback, useEffect, useState } from "react";
import { Toaster } from "sonner";
import ErrorBoundary from "./components/ErrorBoundary";
import { AccessButton, OfflineButton, SourcesButton } from "./components/ops/SystemPanels";
import { Empty, Icon, type IconName } from "./components/ui/kit";
import { useOffline } from "./lib/offline";
import { useTheme } from "./lib/theme";
import { API_URL } from "./lib/catalog";
import { DISCLAIMER } from "./lib/ops";
import { Mark } from "./components/ui/Mark";

// NC Recon, operational build. The frame is three bands:
//   top     brand, the four jobs (Assess, Verify, Conditions, Help), system state
//   middle  the screen
//   bottom  the standing disclaimer and the service connection, always visible
const Ops = lazy(() => import("./screens/Ops"));
const NCDashboard = lazy(() => import("./screens/NCDashboard"));
const Help = lazy(() => import("./screens/Help"));
const Verify = lazy(() => import("./screens/Verify"));
const Field = lazy(() => import("./screens/Field"));
const County = lazy(() => import("./screens/County"));
const Record = lazy(() => import("./screens/Record"));
const Check = lazy(() => import("./screens/Check"));
const IndexPage = lazy(() => import("./screens/IndexPage"));
const Sources = lazy(() => import("./screens/Sources"));

type Screen = "ops" | "field" | "county" | "conditions" | "verify" | "help" | "sources";

/** Pages for the public and for owners: no operator chrome around them. */
function publicPage(): { kind: "record"; token: string } | { kind: "check" | "index" } | null {
  const h = window.location.hash;
  const r = h.match(/^#\/record\/([A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)$/);
  if (r) return { kind: "record", token: r[1] };
  if (h.startsWith("#/check")) return { kind: "check" };
  if (h.startsWith("#/index")) return { kind: "index" };
  return null;
}

function parseHash(): { screen: Screen; area: string | null } {
  const h = window.location.hash;
  const m = h.match(/^#\/ops\/([a-z0-9_]{1,40})$/);
  if (m) return { screen: "ops", area: m[1] };
  if (h.startsWith("#/conditions")) return { screen: "conditions", area: null };
  if (h.startsWith("#/help")) return { screen: "help", area: null };
  if (h.startsWith("#/verify")) return { screen: "verify", area: null };
  if (h.startsWith("#/field")) return { screen: "field", area: null };
  if (h.startsWith("#/county")) return { screen: "county", area: null };
  if (h.startsWith("#/sources")) return { screen: "sources", area: null };
  return { screen: "ops", area: null };
}

const NAV: { id: Screen; label: string; icon: IconName; hint: string }[] = [
  { id: "ops", label: "Assess", icon: "map", hint: "Damage assessments: areas, review, exports" },
  { id: "field", label: "Field", icon: "pin", hint: "Photo reports from the field" },
  { id: "county", label: "County", icon: "file", hint: "Baseline, debris and reimbursement, team keys" },
  { id: "verify", label: "Verify", icon: "check", hint: "Blind checks of uncertain calls" },
  { id: "conditions", label: "Conditions", icon: "signal", hint: "Live rivers, alerts, power, shelters, storms" },
  { id: "help", label: "Help", icon: "book", hint: "How to read and use every output" },
];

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
  const [{ screen, area }, setRoute] = useState(parseHash);
  // undefined until the server says; Conditions waits so no live feed is asked
  // for from an offline laptop
  const offline = useOffline();

  useEffect(() => {
    const onHash = () => setRoute(parseHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const go = useCallback((s: Screen, a: string | null = null) => {
    const hash = s === "ops" ? (a ? `#/ops/${a}` : "#/") : `#/${s}`;
    if (window.location.hash !== hash) window.location.hash = hash;
    setRoute({ screen: s, area: a });
  }, []);

  return (
    <>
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
        <header className="flex h-12 shrink-0 items-center gap-1.5 border-b border-line bg-surface px-2 sm:gap-5 sm:px-4">
          <a
            href="#/"
            onClick={(e) => {
              e.preventDefault();
              go("ops");
            }}
            className="flex items-center gap-2 rounded text-ink"
            aria-label="NC Recon, assessments"
          >
            <Mark className="h-5 w-auto shrink-0 sm:h-[22px]" />
            <span className="title-display hidden text-[19px] sm:inline">NC Recon</span>
          </a>
          <nav aria-label="Main" className="flex h-full items-stretch gap-0.5">
            {NAV.map((n) => {
              const on = screen === n.id;
              return (
                <button
                  key={n.id}
                  onClick={() => go(n.id)}
                  aria-current={on ? "page" : undefined}
                  title={n.hint}
                  aria-label={n.label}
                  className={`relative inline-flex items-center gap-1.5 px-2 text-[13px] lg:px-3 lg:text-sm ${
                    on ? "font-semibold text-ink" : "text-ink-dim hover:text-ink"
                  }`}
                >
                  <Icon name={n.icon} className={on ? "text-accent" : ""} />
                  <span className="max-lg:sr-only">{n.label}</span>
                  {on && <span className="absolute inset-x-2 bottom-0 h-0.5 rounded-t bg-accent" aria-hidden />}
                </button>
              );
            })}
          </nav>
          <div className="ml-auto flex items-center gap-1">
            <OfflineButton />
            <SourcesButton />
            <AccessButton />
            <ThemeToggle />
          </div>
        </header>

        <main id="main" className="relative min-h-0 flex-1 overflow-hidden">
          <Suspense
            fallback={<div className="grid h-full place-items-center text-sm text-ink-dim">Loading…</div>}
          >
            {screen === "ops" && (
              <ErrorBoundary label="The assessment view">
                <Ops key={area ?? "none"} areaId={area} onPickArea={(a) => go("ops", a)} />
              </ErrorBoundary>
            )}
            {screen === "conditions" && (
              <ErrorBoundary label="The conditions map">
                {offline === undefined ? (
                  <div className="grid h-full place-items-center text-sm text-ink-dim">Loading…</div>
                ) : offline?.offline ? (
                  <OfflineConditions lines={offline.unavailable_offline} />
                ) : (
                  <NCDashboard onOpenAssess={() => go("ops")} onOpenAbout={() => go("help")} />
                )}
              </ErrorBoundary>
            )}
            {screen === "field" && (
              <ErrorBoundary label="Field">
                <Field />
              </ErrorBoundary>
            )}
            {screen === "county" && (
              <ErrorBoundary label="County">
                <County />
              </ErrorBoundary>
            )}
            {screen === "verify" && (
              <ErrorBoundary label="Verify">
                <Verify />
              </ErrorBoundary>
            )}
            {screen === "sources" && (
              <ErrorBoundary label="Sources">
                <Sources />
              </ErrorBoundary>
            )}
            {screen === "help" && (
              <ErrorBoundary label="Help">
                <Help />
              </ErrorBoundary>
            )}
          </Suspense>
        </main>

        <footer
          role="note"
          className="flex min-h-7 shrink-0 flex-wrap items-center gap-x-4 gap-y-0.5 border-t border-line bg-surface px-3 py-1 text-[12px] text-ink-dim sm:px-4"
        >
          <Disclaimer />
          <span className="ml-auto hidden items-center gap-1.5 sm:inline-flex">
            {API_URL ? (
              <>
                <span className="h-1.5 w-1.5 rounded-full bg-st-ok" aria-hidden />
                Assessment service connected
              </>
            ) : (
              <>
                <span className="h-1.5 w-1.5 rounded-full bg-st-unknown" aria-hidden />
                No assessment service connected
              </>
            )}
          </span>
        </footer>
      </div>
    </>
  );
}

/** The standing disclaimer: in full on wide screens; on a phone one line,
 * with the full text a tap away. */
function Disclaimer() {
  // shown in full for a few seconds, then shrinks to a short line; the full
  // text is one click away (and always in the tooltip)
  const [open, setOpen] = useState(true);
  useEffect(() => {
    const t = window.setTimeout(() => setOpen(false), 8000);
    return () => window.clearTimeout(t);
  }, []);
  return (
    <button
      className="inline-flex min-w-0 items-start gap-1.5 text-left hover:text-ink"
      onClick={() => setOpen((v) => !v)}
      aria-expanded={open}
      title={DISCLAIMER}
    >
      <Icon name="shield" className="mt-px h-3.5 w-3.5 text-st-warn" />
      <span className={`min-w-0 ${open ? "text-ink" : "truncate text-ink-faint"}`}>
        {open ? DISCLAIMER : "Decision support"}
      </span>
    </button>
  );
}

/** Offline the live feeds cannot be reached (and must not be asked for), so
 * Conditions says so instead of drawing an empty map. */
function OfflineConditions({ lines }: { lines: string[] }) {
  const live = lines.find((x) => /conditions/i.test(x)) ?? "No live conditions while offline.";
  return (
    <div className="mx-auto max-w-md px-4 py-10">
      <Empty icon="signal" title="Live conditions need a network connection">
        <p>{live}</p>
        <p className="mt-2">Assessments in the offline pack still open under Assess.</p>
      </Empty>
    </div>
  );
}

function ThemeToggle() {
  const { effective, cycle } = useTheme();
  return (
    <button
      onClick={cycle}
      className="pressable grid h-8 w-8 place-items-center rounded border border-line bg-surface text-ink-dim hover:text-ink"
      aria-label={`Switch to ${effective === "dark" ? "light" : "dark"} mode`}
      title={`Switch to ${effective === "dark" ? "light" : "dark"} mode`}
    >
      {effective === "dark" ? (
        <svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden>
          <circle cx="8" cy="8" r="3.2" stroke="currentColor" strokeWidth="1.5" />
          <path
            d="M8 1.5v1.6M8 12.9v1.6M14.5 8h-1.6M3.1 8H1.5M12.6 3.4l-1.1 1.1M4.5 11.5l-1.1 1.1M12.6 12.6l-1.1-1.1M4.5 4.5L3.4 3.4"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
          />
        </svg>
      ) : (
        <svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden>
          <path
            d="M13.2 9.4A5.5 5.5 0 016.6 2.8a5.5 5.5 0 106.6 6.6z"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinejoin="round"
          />
        </svg>
      )}
    </button>
  );
}
