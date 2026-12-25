/* Everything that is not the map or a field report, in one place. */
import { useState } from "react";
import { toast } from "sonner";
import { API_URL } from "../../lib/catalog";
import { shownSources, useHealth } from "../../lib/health";
import { labelerName, responderToken, setLabelerName, setResponderToken } from "../../lib/ops";
import { useOffline } from "../../lib/offline";
import { useTheme } from "../../lib/theme";
import { Button, Icon, Popover } from "../ui/kit";

const item = "flex min-h-9 w-full items-center justify-between gap-3 rounded px-2.5 py-1.5 text-left text-[14px] text-ink hover:bg-surface-2 [@media(pointer:coarse)]:min-h-11";

export function Menu() {
  return (
    <Popover
      label="Menu"
      trigger={({ open, toggle, id }) => (
        <button
          onClick={toggle}
          aria-expanded={open}
          aria-controls={id}
          aria-label="Menu"
          title="Menu"
          className="pressable grid h-9 w-9 place-items-center rounded text-ink-dim hover:bg-surface-2 hover:text-ink [@media(pointer:coarse)]:h-11 [@media(pointer:coarse)]:w-11"
        >
          <svg viewBox="0 0 16 16" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" aria-hidden>
            <path d="M2 4.5h12M2 8h12M2 11.5h12" />
          </svg>
        </button>
      )}
    >
      {(close) => <Items close={close} />}
    </Popover>
  );
}

function Items({ close }: { close: () => void }) {
  const { effective, cycle } = useTheme();
  const { h, err } = useHealth();
  const offline = !!useOffline()?.offline;
  const away = shownSources(h).filter((s) => s.status === "down" || s.status === "stale").length;
  const [key, setKey] = useState(false);
  const signed = !!responderToken();
  const link = (href: string, label: string, note?: string) => (
    <a href={href} onClick={close} className={item}>
      {label}
      {note && <span className="text-xs text-ink-faint">{note}</span>}
    </a>
  );
  if (key) return <KeyForm signed={signed} close={close} />;
  return (
    <nav aria-label="More" className="-m-1.5">
      {link("#/verify", "Check uncertain buildings")}
      {link("#/count", "Count damaged homes")}
      {link("#/county", "County records")}
      {link("#/sources", "Data sources", !API_URL || err || offline ? "not checked" : away ? `${away} behind` : undefined)}
      {link("#/help", "Help")}
      <hr className="my-1.5 border-line" />
      {link("#/check", "Check a street")}
      {link("#/index", "Damage index")}
      {link("/", "ncrecon.com")}
      <hr className="my-1.5 border-line" />
      <button className={item} onClick={cycle}>
        {effective === "dark" ? "Light mode" : "Dark mode"}
      </button>
      <button className={item} onClick={() => setKey(true)}>
        Access key
        <span className="text-xs text-ink-faint">{signed ? labelerName() || "set" : "optional"}</span>
      </button>
    </nav>
  );
}

function KeyForm({ signed, close }: { signed: boolean; close: () => void }) {
  const [tok, setTok] = useState(responderToken());
  const [who, setWho] = useState(labelerName());
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        setResponderToken(tok);
        setLabelerName(who);
        toast("Saved in this browser.");
        close();
      }}
    >
      <div className="text-sm font-semibold text-ink">Access key</div>
      <label className="mt-3 block text-xs font-medium text-ink-dim" htmlFor="acc-token">
        Your NC Recon key
      </label>
      <input id="acc-token" type="password" value={tok} onChange={(e) => setTok(e.target.value)} className="field mt-1" autoComplete="off" />
      <label className="mt-2 block text-xs font-medium text-ink-dim" htmlFor="acc-who">
        Your name or initials, saved with each label
      </label>
      <input id="acc-who" value={who} onChange={(e) => setWho(e.target.value)} className="field mt-1" />
      <div className="mt-3 flex gap-2">
        <Button type="submit" variant="primary" size="sm">
          Save
        </Button>
        {signed && (
          <Button
            type="button"
            size="sm"
            variant="ghost"
            onClick={() => {
              setResponderToken("");
              close();
            }}
          >
            Sign out
          </Button>
        )}
        <Button type="button" size="sm" variant="ghost" className="ml-auto" onClick={close} icon={<Icon name="x" className="h-3.5 w-3.5" />}>
          Close
        </Button>
      </div>
    </form>
  );
}
