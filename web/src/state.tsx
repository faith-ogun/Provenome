import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';

type AsOf = { at: string | null; setAt: (v: string) => void; versions: string[]; setVersions: (v: string[]) => void };

const Ctx = createContext<AsOf>({ at: null, setAt: () => {}, versions: [], setVersions: () => {} });

/** Which version of the current paper the site is showing. Defaults to the latest. */
export function AsOfProvider({ children }: { children: ReactNode }) {
  const [versions, setVersions] = useState<string[]>([]);
  const [at, setAt] = useState<string | null>(null);
  useEffect(() => { setAt(versions.length ? versions[versions.length - 1] : null); }, [versions.join(',')]);
  return <Ctx.Provider value={{ at, setAt, versions, setVersions }}>{children}</Ctx.Provider>;
}

export const useAsOf = () => useContext(Ctx);
