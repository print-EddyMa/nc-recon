/* Hallmark · screen: Help · macrostructure: Long Document with a
 * contents rail. Plain, printable, one section per job; every map mark and
 * every key on the other screens is explained here. */
import { DISCLAIMER, FEMA, FEMA_LABEL } from "../lib/ops";
import { StatusShape } from "../components/ops/Respond";
import { Kbd, Swatch } from "../components/ui/kit";
import type { ReactNode } from "react";

const SECTIONS: [string, string][] = [
  ["start", "Quick start"],
  ["map", "Reading the map"],
  ["numbers", "Numbers you can report"],
  ["tabs", "The tabs of an area"],
  ["field", "Field reports"],
  ["county", "County"],
  ["limits", "What it cannot see"],
  ["keys", "Keyboard"],
  ["access", "Access and privacy"],
  ["contact", "Contact"],
];

const START: [string, string, ReactNode][] = [
  ["#/", "See the damage", "Assess, open an area. The map colours every building by FEMA level; the panel has the counts."],
  ["#/", "Assess a new place", "Assess, New assessment. Say what happened, find the place, check for imagery, run. A small area takes about 2 minutes."],
  ["#/field", "Report a building", "Field, take a photo, confirm the building, choose a level. It works without signal and sends later."],
  ["#/conditions", "Watch conditions", "Conditions has gauges, warnings, road closures, outages, shelters and cameras, live."],
  ["#/county", "Prepare or recover", "County has every building on record, past disasters, debris loads and reimbursement projects."],
];

export default function Help() {
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto grid max-w-5xl gap-10 px-5 py-8 md:grid-cols-[180px_minmax(0,1fr)]">
        <nav aria-label="Contents" className="hidden md:block print:hidden">
          <div className="label mb-2">Contents</div>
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
          <p className="mt-3 rounded border border-st-warn/40 bg-st-warn/10 px-3 py-2 text-sm font-medium">{DISCLAIMER}</p>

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

          <Section id="map" title="Reading the map">
            <ul className="space-y-1.5">
              {FEMA.map((c) => (
                <li key={c} className="flex items-center gap-2">
                  <Swatch c={c} className="h-3.5 w-3.5" /> <b>{FEMA_LABEL[c]}</b>
                </li>
              ))}
              <li className="flex items-center gap-2">
                <Swatch c="none" className="h-3.5 w-3.5" />
                <span>
                  <b>Not assessed</b>: known to be there, but the imagery was never read. Counted, never dropped.
                </span>
              </li>
              <li className="flex items-center gap-2">
                <span className="h-3.5 w-3.5 shrink-0 rounded-[2px] border-2 border-review" />
                <span>
                  <b>Blue outline</b>: a person should look. The building panel says why.
                </span>
              </li>
            </ul>
            <p className="mt-2">
              Colour is the most likely level. A faint fill is an uncertain one. Tap a level in the legend to hide it.
              After, Before and Swipe switch the assessment&apos;s own photos; the darker ground around the square is
              ordinary map imagery, not from the event.
            </p>
          </Section>

          <Section id="numbers" title="Numbers you can report">
            <ul className="list-disc space-y-1.5 pl-5">
              <li>Report the expected count with its 80% range, not a count of coloured buildings.</li>
              <li>The model&apos;s probabilities are not yet calibrated, so real uncertainty is at least that wide.</li>
              <li>Quote the as-of time with every number.</li>
              <li>The need index ranks census tracts for attention. It does not decide eligibility.</li>
            </ul>
          </Section>

          <Section id="tabs" title="The tabs of an area">
            <dl className="space-y-3">
              <Def t="Overview">Counts, people likely displaced, losses, and every download (FEMA packet, GIS, TAK).</Def>
              <Def t="Brief">The situation in six lines, each tied to numbered evidence you can open.</Def>
              <Def t="Review">
                Uncertain and severe calls, worst first. Compare before and after, then choose a level. With a key it is
                recorded as ground truth; without one it is a suggestion.
              </Def>
              <Def t="Respond">
                FEMA lifelines, who is cut off, where to search first, landing candidates, losses and supplies.
                <ul className="mt-2 grid gap-1.5 text-sm sm:grid-cols-2">
                  {(
                    [
                      ["green", "Stable: facilities found, none flagged"],
                      ["yellow", "Strained: one disrupted, or a critical one at risk"],
                      ["red", "Disrupted: a critical facility is down"],
                      ["grey", "Unknown: nothing found or checked. Never read as fine."],
                    ] as const
                  ).map(([s, t]) => (
                    <li key={s} className="flex items-start gap-2">
                      <span className="mt-1">
                        <StatusShape s={s} />
                      </span>
                      {t}
                    </li>
                  ))}
                </ul>
                <p className="mt-2">
                  Landing candidates come from slope, clearing and land cover. Wires, poles and soft ground are not in
                  the data, so they are never approved landing zones.
                </p>
              </Def>
              <Def t="Checks">
                Each assessment&apos;s self-checks, and how its calls compare with inspectors&apos; and search teams&apos; records.
              </Def>
              <Def t="Verify (in the main menu)">
                The blind version of Review: three people judge each building from the photos alone, without the
                model&apos;s call.
              </Def>
            </dl>
          </Section>

          <Section id="field" title="Field reports">
            <p>
              Take a photo and choose from the nearest buildings. If the phone will not share its location, type the
              address. Reports wait on the phone until there is signal and are never filed twice.
            </p>
            <p className="mt-2">
              An inspector&apos;s report, filed with a key, replaces the imagery call in every count. A report filed
              without a key waits until the county confirms it.
            </p>
          </Section>

          <Section id="county" title="County">
            <p>
              Load the county&apos;s buildings before a storm, so field reports carry a value from day one. Debris loads
              are volume times how full the truck was, as monitors record them. Projects follow FEMA Public Assistance
              categories A to G and download as Excel. Nothing is overwritten: every change is kept.
            </p>
          </Section>

          <Section id="limits" title="What it cannot see">
            <ul className="list-disc space-y-1 pl-5">
              <li>Water damage inside a home.</li>
              <li>Roofs under trees, cloud, haze or shadow.</li>
              <li>Homes newer than the building outlines.</li>
              <li>Anywhere no aircraft or satellite photographed after the event.</li>
            </ul>
            <p className="mt-2">
              The damage model was trained on other disasters. Its accuracy in North Carolina is not yet validated.
            </p>
          </Section>

          <Section id="keys" title="Keyboard">
            <table className="w-full text-sm">
              <tbody>
                {(
                  [
                    [["N"], "New assessment"],
                    [["B"], "Hold to see the before image"],
                    [["0", "4"], "Choose a damage level (open building)"],
                    [["x"], "Can't tell"],
                    [["j", "k"], "Next, previous in the queue"],
                    [["Esc"], "Close the building, or stop picking"],
                  ] as [string[], string][]
                ).map(([ks, t]) => (
                  <tr key={t} className="border-t border-line">
                    <td className="w-32 py-1.5">
                      {ks.map((k, i) => (
                        <span key={k}>
                          {i > 0 && <span className="px-1 text-ink-faint">{ks[0] === "0" ? "–" : " "}</span>}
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
              <li>Right now everything here opens without a key.</li>
              <li>
                Work done without a key never counts as official: reports wait for confirmation, labels are suggestions,
                and there is a daily limit.
              </li>
              <li>
                A key (top right) is needed to confirm reports and to see field photos, notes and reporters&apos; names.
              </li>
              <li>The address search is answered by OpenStreetMap, asked by our server, not by your browser.</li>
            </ul>
          </Section>

          <Section id="contact" title="Contact">
            <p>
              Free and open source (Apache 2.0). For a pilot, a question or a security problem, write to{" "}
              <a className="underline" href="mailto:ma.eddy.work@gmail.com">
                ma.eddy.work@gmail.com
              </a>
              . Every feed and its licence is on{" "}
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

function Def({ t, children }: { t: string; children: ReactNode }) {
  return (
    <div>
      <dt className="font-semibold">{t}</dt>
      <dd className="text-ink-dim">{children}</dd>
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
