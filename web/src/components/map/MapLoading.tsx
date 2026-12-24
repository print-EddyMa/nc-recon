import { useEffect, useState } from "react";
import { Spinner } from "../ui/kit";

/** Over a map that has not drawn yet: says it is loading, then that it is
 * slow, or that this browser cannot draw maps at all. */
export function MapLoading({ drawn, failed }: { drawn: boolean; failed: boolean }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    if (drawn || failed) return;
    const t = window.setTimeout(() => setSlow(true), 9000);
    return () => window.clearTimeout(t);
  }, [drawn, failed]);
  if (drawn && !failed) return null;
  return (
    <div className="pointer-events-none absolute inset-0 z-[5] grid place-items-center" role="status">
      <div className="panel flex max-w-[18rem] items-center gap-2.5 px-3.5 py-2.5 text-[13px] text-ink-dim">
        {failed ? (
          "This browser cannot draw the map. Every figure is still in the panel."
        ) : (
          <>
            <Spinner /> {slow ? "Still loading the map. The figures already work." : "Loading map…"}
          </>
        )}
      </div>
    </div>
  );
}
