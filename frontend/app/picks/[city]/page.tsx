import type { Metadata } from 'next';
import type { Persona } from '@/lib/types';
import { CITIES, PERSONAS } from '@/lib/types';
import { fetchPicks } from '@/lib/api';
import PicksClient from './PicksClient';

export async function generateMetadata(props: PageProps<'/picks/[city]'>): Promise<Metadata> {
  const { city } = await props.params;
  const display = city.charAt(0).toUpperCase() + city.slice(1).replace(/-/g, ' ');
  return {
    title: `Our Picks · ${display} — Havenly`,
    description: `Top-rated BC neighbourhoods in ${display} by lifestyle persona.`,
  };
}

export default async function PicksPage(props: PageProps<'/picks/[city]'>) {
  const { city } = await props.params;
  const { persona = 'family' } = await props.searchParams ?? {};
  const personaVal = String(persona) as Persona;

  const picks = await fetchPicks(city, personaVal);

  return (
    <PicksClient
      city={city}
      persona={personaVal}
      picks={picks}
      cities={CITIES}
      personas={PERSONAS}
    />
  );
}
