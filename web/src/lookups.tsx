import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "./api/endpoints";
import type { Corpus, Detector, Org } from "./api/types";

interface Lookups {
  orgs: Org[];
  detectors: Detector[];
  corpora: Corpus[];
  orgName: (id: string | null | undefined) => string;
  detectorName: (id: string | null | undefined) => string;
  corpusLabel: (id: string | null | undefined) => string;
  detector: (id: string | null | undefined) => Detector | undefined;
  refresh: () => Promise<void>;
}

const LookupContext = createContext<Lookups | null>(null);

export function LookupProvider({ children }: { children: ReactNode }) {
  const [orgs, setOrgs] = useState<Org[]>([]);
  const [detectors, setDetectors] = useState<Detector[]>([]);
  const [corpora, setCorpora] = useState<Corpus[]>([]);

  const refresh = useCallback(async () => {
    const [o, d, c] = await Promise.allSettled([api.orgs.list(), api.detectors.list({ include_archived: true }), api.corpora.list()]);
    if (o.status === "fulfilled") setOrgs(o.value);
    if (d.status === "fulfilled") setDetectors(d.value);
    if (c.status === "fulfilled") setCorpora(c.value);
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const value = useMemo<Lookups>(() => {
    const orgById = new Map(orgs.map((o) => [o.id, o]));
    const detById = new Map(detectors.map((d) => [d.id, d]));
    const corpusById = new Map(corpora.map((c) => [c.id, c]));
    return {
      orgs,
      detectors,
      corpora,
      orgName: (id) => (id ? orgById.get(id)?.name ?? id.slice(0, 8) : "—"),
      detectorName: (id) => (id ? detById.get(id)?.name ?? id.slice(0, 8) : "—"),
      corpusLabel: (id) => {
        if (!id) return "—";
        const c = corpusById.get(id);
        return c ? `${c.name}@${c.version}` : id.slice(0, 8);
      },
      detector: (id) => (id ? detById.get(id) : undefined),
      refresh,
    };
  }, [orgs, detectors, corpora, refresh]);

  return <LookupContext.Provider value={value}>{children}</LookupContext.Provider>;
}

export function useLookups(): Lookups {
  const ctx = useContext(LookupContext);
  if (!ctx) throw new Error("useLookups outside LookupProvider");
  return ctx;
}
