/* The one search box. Matches as you type against what the browser already
 * has; Enter on an address asks the server once. Arrow keys, Enter, Esc, and
 * "/" from anywhere. */
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { buildIndex, findLocal, findRemote, looksLikeAddress, type FindIndex, type Hit } from "../../lib/find";
import { Icon, Kbd, Spinner } from "../ui/kit";

type Row = { hit: Hit } | { ask: string };

export function Search({ live, onPick, className = "" }: { live: boolean; onPick: (h: Hit) => void; className?: string }) {
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [ix, setIx] = useState<FindIndex | null>(null);
  const [at, setAt] = useState(0);
  const [busy, setBusy] = useState(false);
  // answers from the server for the text they were asked with
  const [remote, setRemote] = useState<{ q: string; hits: Hit[]; err?: string } | null>(null);

  // built when the box is first used, and again if it has sat for a while
  const built = useRef(0);
  const coming = useRef<Promise<FindIndex> | null>(null);
  const prepare = useCallback(() => {
    if (Date.now() - built.current < 5 * 60_000) return;
    built.current = Date.now();
    coming.current = buildIndex(live);
    void coming.current.then(setIx);
  }, [live]);

  const rows = useMemo<Row[]>(() => {
    const t = q.trim();
    if (remote && remote.q === t) return remote.hits.map((hit) => ({ hit }));
    const local = findLocal(ix, t).map((hit) => ({ hit }));
    if (t.length < 3 || (local[0]?.hit.key === "xy")) return local;
    const ask = { ask: t };
    return looksLikeAddress(t) || !local.length ? [ask, ...local] : [...local, ask];
  }, [ix, q, remote]);
  const cur = Math.min(at, Math.max(0, rows.length - 1));

  useEffect(() => {
    if (!open) return;
    const out = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    window.addEventListener("mousedown", out);
    return () => window.removeEventListener("mousedown", out);
  }, [open]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (e.key !== "/" || e.metaKey || e.ctrlKey || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName)) return;
      if (!input.current?.offsetParent) return; // the other copy of the box is the one on screen
      e.preventDefault();
      input.current.focus();
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);

  const choose = async (r: Row | undefined) => {
    if (!r || busy) return;
    if ("hit" in r) {
      setOpen(false);
      setQ("");
      setRemote(null);
      input.current?.blur();
      onPick(r.hit);
      return;
    }
    setBusy(true);
    // Enter pressed before the lists were in: match against them first
    if (!ix && coming.current) {
      const here = findLocal(await coming.current, r.ask);
      if (here.length && !looksLikeAddress(r.ask)) {
        setBusy(false);
        setOpen(false);
        setQ("");
        input.current?.blur();
        onPick(here[0]);
        return;
      }
    }
    try {
      const hits = await findRemote(r.ask);
      setAt(0);
      if (hits.length === 1) {
        setBusy(false);
        setOpen(false);
        setQ("");
        input.current?.blur();
        onPick(hits[0]);
        return;
      }
      setRemote({ q: r.ask, hits, err: hits.length ? undefined : "Nothing found. Add the town, or try fewer words." });
    } catch (e) {
      setRemote({ q: r.ask, hits: [], err: (e as Error).message });
    }
    setBusy(false);
  };

  const list = `${id}-list`;
  const err = remote && remote.q === q.trim() ? remote.err : undefined;
  return (
    <div ref={box} className={`relative ${className}`} role="search">
      <Icon name="search" className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-faint" />
      <input
        ref={input}
        value={q}
        onChange={(e) => {
          setQ(e.target.value);
          setAt(0);
          setOpen(true);
        }}
        onFocus={() => {
          prepare();
          setOpen(true);
        }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            setOpen(true);
            if (rows.length) setAt((cur + (e.key === "ArrowDown" ? 1 : rows.length - 1)) % rows.length);
          } else if (e.key === "Enter") {
            e.preventDefault();
            void choose(rows[cur]);
          } else if (e.key === "Escape") {
            if (open) setOpen(false);
            else input.current?.blur();
          }
        }}
        role="combobox"
        aria-expanded={open}
        aria-controls={list}
        aria-autocomplete="list"
        aria-activedescendant={open && rows.length ? `${id}-${cur}` : undefined}
        aria-label="Search disasters, counties, towns and addresses"
        placeholder="Search any place or disaster"
        autoComplete="off"
        maxLength={120}
        spellCheck={false}
        enterKeyHint="search"
        className="h-9 w-full rounded border border-line-strong bg-canvas pl-8 pr-9 text-[14px] text-ink placeholder:text-ink-faint focus:border-ink focus:outline-none [@media(pointer:coarse)]:h-11 [@media(pointer:coarse)]:text-[16px]"
      />
      <span className="absolute right-2.5 top-1/2 -translate-y-1/2">
        {busy ? <Spinner /> : !open && <Kbd className="hidden md:inline-block">/</Kbd>}
      </span>
      {open && (rows.length > 0 || err || !ix) && (
        <div className="panel absolute inset-x-0 top-[calc(100%+4px)] z-50 max-h-[min(70vh,460px)] overflow-y-auto py-1">
          {!ix && !rows.length && <p className="px-3 py-2 text-[13px] text-ink-dim">Loading…</p>}
          {err && (
            <p className="px-3 py-2 text-[13px] text-ink-dim" role="status">
              {err}
            </p>
          )}
          <ul id={list} role="listbox" aria-label="Results">
            {rows.map((r, i) => (
              <li
                key={"hit" in r ? r.hit.key : "ask"}
                id={`${id}-${i}`}
                role="option"
                aria-selected={i === cur}
                // mousedown, so the box keeps focus until the choice is made
                onMouseDown={(e) => {
                  e.preventDefault();
                  void choose(r);
                }}
                onMouseMove={() => i !== cur && setAt(i)}
                className={`flex cursor-pointer items-baseline gap-3 px-3 py-2 ${i === cur ? "bg-surface-2" : ""}`}
              >
                {"hit" in r ? (
                  <>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-[14px] text-ink">{r.hit.title}</span>
                      {r.hit.sub && <span className="block truncate text-xs text-ink-faint">{r.hit.sub}</span>}
                    </span>
                    <span className="shrink-0 text-xs text-ink-faint">{r.hit.kind}</span>
                  </>
                ) : (
                  <span className="min-w-0 flex-1 truncate text-[14px] text-ink-dim">
                    Look up <b className="font-semibold text-ink">{r.ask}</b> as an address or place
                  </span>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
