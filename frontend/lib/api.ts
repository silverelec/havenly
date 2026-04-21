import type { ScanResult, PickItem, Persona } from './types';

const BASE = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000';

export async function fetchScan(
  postal: string,
  persona: Persona,
): Promise<ScanResult | null> {
  try {
    const res = await fetch(
      `${BASE}/api/scan?postal=${encodeURIComponent(postal)}&persona=${persona}`,
      { next: { revalidate: 86400 } },
    );
    if (!res.ok) return null;
    return res.json() as Promise<ScanResult>;
  } catch {
    return null;
  }
}

export async function fetchPicks(
  city: string,
  persona: Persona,
): Promise<PickItem[]> {
  try {
    const res = await fetch(
      `${BASE}/api/picks?city=${encodeURIComponent(city)}&persona=${persona}`,
      { next: { revalidate: 86400 } },
    );
    if (!res.ok) return [];
    return res.json() as Promise<PickItem[]>;
  } catch {
    return [];
  }
}
