// An example of the private report an owner can be sent. One real record from
// the Swannanoa assessment (Hurricane Helene), without its address, grid
// reference or id. The two photos are NC OneMap's.
import { FEMA, FEMA_HEX, FEMA_LABEL, type FemaClass } from "../../lib/ops";

const LEVEL: FemaClass = "destroyed";
// whole percent, rounded so the five add up to 100
const PCT: Record<FemaClass, number> = { no_damage: 0, affected: 0, minor: 3, major: 21, destroyed: 76 };
const EVIDENCE: [string, string][] = [
  ["Before and after photos", "Point to Destroyed"],
  ["Change at the building", "Well above what is typical for the town"],
  ["Flood depth", "Not available: no river level published here"],
];
const PHOTOS = [
  ["before.jpg", "Before", "February 2023", "A home on its lot, seen from above"],
  ["after.jpg", "After", "Spring 2025", "The same lot after the storm: bare ground, no home"],
] as const;

export function ExampleReport() {
  return (
    <article className="grid gap-8 rounded-xl border border-line bg-canvas p-5 sm:p-7 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      <div className="grid min-w-0 grid-cols-2 gap-3 self-start">
        {PHOTOS.map(([file, title, when, alt]) => (
          <figure key={file} className="m-0 min-w-0">
            <img
              src={`${import.meta.env.BASE_URL}example/${file}`}
              alt={alt}
              width={480}
              height={480}
              className="aspect-square w-full rounded-lg border border-line object-cover"
            />
            <figcaption className="mt-2 text-xs text-ink-dim">
              <b className="font-semibold text-ink">{title}</b> · {when}
            </figcaption>
          </figure>
        ))}
      </div>
      <div className="min-w-0">
        <p className="text-sm text-ink-faint">Example · a home in Swannanoa, Hurricane Helene · address removed</p>
        <p className="mt-2 flex flex-wrap items-baseline gap-x-3">
          <span className="text-[clamp(2.25rem,5vw,3.25rem)] font-medium leading-none tracking-[-0.04em]">{FEMA_LABEL[LEVEL]}</span>
          <span className="tnum text-lg text-ink-dim">{PCT[LEVEL]}% likely</span>
        </p>
        <ul className="mt-5 grid gap-2 text-sm" aria-label="Probability of each damage level">
          {FEMA.map((c) => (
            <li key={c} className="grid grid-cols-[6.5rem_1fr_2.75rem] items-center gap-3">
              <span className={c === LEVEL ? "font-semibold" : "text-ink-dim"}>{FEMA_LABEL[c]}</span>
              <span className="h-2 overflow-hidden rounded-full bg-surface-2">
                <span className="block h-full" style={{ width: `${PCT[c]}%`, background: FEMA_HEX[c] }} />
              </span>
              <span className="tnum text-right text-ink-dim">{PCT[c]}%</span>
            </li>
          ))}
        </ul>
        <dl className="mt-5 divide-y divide-line border-y border-line text-sm">
          {EVIDENCE.map(([k, v]) => (
            <div key={k} className="grid gap-0.5 py-2.5 sm:grid-cols-[11rem_1fr] sm:gap-3">
              <dt className="font-medium">{k}</dt>
              <dd className="text-ink-dim">{v}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-4 text-sm text-ink-dim">
          Not confirmed by anyone at the building. In our one test against county records, 1 in 9 flood damage calls was right, so an
          inspection on the ground decides.
        </p>
      </div>
    </article>
  );
}
