// ------------------------------------------------------------
// AbandonedPanel.tsx - Feature 2: abandoned vehicle detection panel
// Shows every slot whose car has stayed far longer than normal for
// its slot type (z-score over past completed bookings). Operator
// only, since a raw detection has no driver account to show instead.
// Data: GET /api/abandoned/flags (abandoned_vehicle.py).
// ------------------------------------------------------------
import { useEffect, useState } from "react";
import { AlertTriangle, Car } from "lucide-react";
import { getAbandonedFlags } from "../api";
import type { AbandonedStatus } from "../types";
import { formatMinutes } from "./EvChargers";

// refreshed every 5 seconds, same cadence as the EV chargers panel
export function useAbandonedFlags(enabled: boolean) {
  const [data, setData] = useState<AbandonedStatus | null>(null);
  useEffect(() => {
    if (!enabled) {
      setData(null);
      return;
    }
    let alive = true;
    const load = async () => {
      try {
        const d = await getAbandonedFlags();
        if (alive) setData(d);
      } catch {
        // backend down or not an operator: keep the last data
      }
    };
    load();
    const t = setInterval(load, 5000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, [enabled]);
  return data;
}

const TYPE_LABEL = { standard: "Standard", ev_charging: "EV charging", handicapped: "Accessible" } as const;

export default function AbandonedPanel({ data }: { data: AbandonedStatus }) {
  if (data.flags.length === 0) return null; // nothing to show - stay out of the way

  return (
    <section className="card overflow-hidden border-rose-200 dark:border-rose-500/30">
      <div className="flex flex-wrap items-center gap-3 border-b border-rose-100 px-5 py-4 dark:border-rose-500/20">
        <span className="flex size-9 items-center justify-center rounded-lg bg-rose-50 text-rose-600 dark:bg-rose-500/15 dark:text-rose-400">
          <AlertTriangle className="size-5" />
        </span>
        <div className="min-w-0 flex-1">
          <h3 className="font-semibold">Possible abandoned vehicles</h3>
          <p className="text-xs text-stone-500 dark:text-stone-400">
            Parked much longer than usual for their slot type (z-score over {data.threshold})
          </p>
        </div>
        <span className="chip bg-rose-50 text-rose-700 dark:bg-rose-500/15 dark:text-rose-300">
          {data.flags.length} flagged
        </span>
      </div>

      <ul className="divide-y divide-stone-100 dark:divide-stone-800">
        {data.flags.map((f) => (
          <li key={f.slot_id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3 text-sm">
            <span className="w-12 text-lg font-extrabold tracking-tight">{f.slot_code}</span>
            <span className="chip w-32 justify-center bg-stone-100 text-stone-600 dark:bg-stone-800 dark:text-stone-300">
              <Car className="size-3.5" /> {TYPE_LABEL[f.slot_type]}
            </span>
            <div className="min-w-0 flex-1 text-rose-600 dark:text-rose-400">
              Occupied {formatMinutes(f.minutes_occupied)} · z={f.z_score.toFixed(1)}
            </div>
          </li>
        ))}
      </ul>

      <p className="border-t border-stone-100 bg-stone-50 px-5 py-2.5 text-xs text-stone-500 dark:border-stone-800 dark:bg-stone-800/40 dark:text-stone-400">
        A slot is flagged once per occupancy session - it clears automatically once the space is free again
      </p>
    </section>
  );
}
