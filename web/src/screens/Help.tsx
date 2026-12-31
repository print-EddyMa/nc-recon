/* Hallmark · screen: Help · macrostructure: Long Document with a
 * contents rail. One short section per question a crew member asks. */
import { DISCLAIMER, FEMA, FEMA_LABEL } from "../lib/ops";
import { StatusShape } from "../components/ops/Respond";
import { Kbd, Swatch } from "../components/ui/kit";
import type { ReactNode } from "react";

const SECTIONS: [string, string][] = [
  ["start", "Quick start"],
  ["map", "Map colours"],
  ["numbers", "Numbers you can report"],
  ["field", "Field reports"],
  ["limits", "What it cannot see"],
  ["keys", "Keyboard"],
  ["access", "Access and privacy"],
  ["contact", "Contact"],
];

const START: [string, string, ReactNode][] = [
  ["#/", "Find anything", "One search for a town, county, address, grid reference, or any disaster back to 1954. Press / to start."],
  ["#/", "See what is happening", "The map opens on weather alerts, high rivers, damage reports and open shelters. Layers adds the rest."],
  ["#/", "See the damage", "Open an assessed place. Export has the FEMA packet, GIS files and brief."],
  ["#/new", "Assess a new place", "New assessment. Pick what happened and where. A small area takes about 5 minutes."],
  ["#/", "Settle uncertain calls", "In a place, open Review. Compare before and after and choose a level."],
  ["#/", "Plan the response", "In a place, open Response plan: who is cut off, where to search first, landing sites to scout."],
  ["#/count", "Count damaged homes", "In the menu. Crews visit a drawn sample of homes; you get at least how many are badly damaged, with a range."],
  ["#/field", "Report a building", "Field. Take a photo, pick the building, choose a level. Works without signal."],
  ["#/county", "Track recovery", "County records, in the menu. Debris loads and FEMA Public Assistance projects, with Excel downloads."],
];

export default function Help() {
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto grid max-w-5xl gap-10 px-5 py-8 md:grid-cols-[180px_minmax(0,1fr)]">
        <nav aria-label="Contents" className="hidden md:block print:hidden">
          <ol className="space-y-1 text-[13px]">
            {SECTIONS.map(([id, t]) => (
              <li key={id}>
                <a href={`#help-${id}`} className="text-ink-dim hover:text-ink" onClick={(e) => jump(e, id)}>
                  {t}
                </a>
              </li>
            ))}
          </ol>
        </nav>

        <article className="max-w-[68ch] text-[15px] leading-relaxed text-ink">
          <h1 className="title-display text-[34px]">Using NC Recon</h1>
          <p className="mt-2 text-sm text-ink-dim">{DISCLAIMER}</p>

          <Section id="start" title="Quick start">
            <ul className="divide-y divide-line border-y border-line">
              {START.map(([href, t, d]) => (
                <li key={t}>
                  <a href={href} className="group grid gap-x-4 py-3 sm:grid-cols-[11rem_minmax(0,1fr)]">
                    <b className="group-hover:text-accent group-hover:underline">{t}</b>
                    <span className="text-ink-dim">{d}</span>
                  </a>
                </li>
              ))}
            </ul>
          </Section>

          <Section id="map" title="Map colours">
            <ul className="grid gap-x-8 gap-y-1.5 sm:grid-cols-2">
              {FEMA.map((c) => (
                <li key={c} className="flex items-center gap-2">
                  <Swatch c={c} className="h-3.5 w-3.5" /> {FEMA_LABEL[c]}
                </li>
              ))}
              <li className="flex items-center gap-2">
                <Swatch c="none" className="h-3.5 w-3.5" /> Not assessed: no usable image
              </li>
              <li className="flex items-center gap-2">
                <span className="h-3.5 w-3.5 shrink-0 rounded-[2px] border-2 border-review" /> A person should check it
              </li>
              {(
                [
                  ["green", "Lifeline stable"],
                  ["yellow", "Lifeline strained"],
                  ["red", "Lifeline disrupted"],
                  ["grey", "Lifeline unknown, not fine"],
                ] as const
              ).map(([st, t]) => (
                <li key={st} className="flex items-center gap-2">
                  <StatusShape s={st} /> {t}
                </li>
              ))}
            </ul>
            <p className="mt-3 text-ink-dim">A faint fill is an uncertain call. Tap a level in the legend to hide it.</p>
          </Section>

          <Section id="numbers" title="Numbers you can report">
            <ul className="list-disc space-y-1.5 pl-5">
              <li>Report a count from visits: the "at least" number, the range, and the time of the last result.</li>
              <li>After a flood or wind, imagery only says where to look first. It gives no level and no total.</li>
              <li>After a wildfire, the imagery total is an estimate until crews have been.</li>
              <li>Do not count coloured buildings on the map. Uncertain ones would be counted as sure.</li>
              <li>The need ranking says where to look first. It does not decide who is eligible.</li>
            </ul>
          </Section>

          <Section id="field" title="Field reports">
            <ul className="list-disc space-y-1.5 pl-5">
              <li>Open a visit list once with signal and it stays on the phone, with its map, even with no signal at all.</li>
              <li>Reports wait on the phone until there is signal, and are never filed twice.</li>
              <li>A report filed with a county key replaces the imagery call in every count.</li>
              <li>A report filed without a key waits until the county confirms it.</li>
            </ul>
          </Section>

          <Section id="limits" title="What it cannot see">
            <ul className="list-disc space-y-1.5 pl-5">
              <li>Water damage inside a building whose roof is intact. After a flood, "No damage signs" does not mean no damage.</li>
              <li>Roofs under trees, cloud, haze or shadow.</li>
              <li>Homes missing from the building list. A count is only about the homes on its list, so add the ones crews find.</li>
              <li>Anywhere not photographed after the event.</li>
            </ul>
          </Section>

          <Section id="keys" title="Keyboard">
            <table className="w-full text-sm">
              <tbody>
                {(
                  [
                    [["/"], "Search"],
                    [["N"], "New assessment"],
                    [["B"], "Hold to see the before image"],
                    [["0", "4"], "Choose a damage level for the open building"],
                    [["x"], "Can't tell"],
                    [["j", "k"], "Next, previous in the queue"],
                    [["Esc"], "Close the building"],
                  ] as [string[], string][]
                ).map(([ks, t]) => (
                  <tr key={t} className="border-t border-line">
                    <td className="w-32 py-1.5">
                      {ks.map((k, i) => (
                        <span key={k}>
                          {i > 0 && <span className="px-1 text-ink-faint">{ks[0] === "0" ? "to" : " "}</span>}
                          <Kbd>{k}</Kbd>
                        </span>
                      ))}
                    </td>
                    <td className="py-1.5 text-ink-dim">{t}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Section>

          <Section id="access" title="Access and privacy">
            <ul className="list-disc space-y-1.5 pl-5">
              <li>Everything opens without a key. Work done without one is a suggestion until the county confirms it.</li>
              <li>A key (in the menu) is needed to confirm reports and to see field photos, notes and names.</li>
              <li>Address searches go to OpenStreetMap from our server, not from your browser.</li>
            </ul>
          </Section>

          <Section id="contact" title="Contact">
            <p>
              For a pilot, a question or a security problem, write to{" "}
              <a className="underline" href="mailto:ma.eddy.work@gmail.com">
                ma.eddy.work@gmail.com
              </a>
              . Every source and its licence is under{" "}
              <a className="underline" href="#/sources">
                Data sources
              </a>
              .
            </p>
          </Section>
        </article>
      </div>
    </div>
  );
}

function jump(e: React.MouseEvent, id: string) {
  e.preventDefault();
  document.getElementById(`help-${id}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
}

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section id={`help-${id}`} className="scroll-mt-6 border-t border-line pt-6 mt-8 first-of-type:mt-6">
      <h2 className="mb-2 text-lg">{title}</h2>
      {children}
    </section>
  );
}
