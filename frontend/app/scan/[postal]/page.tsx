import type { Metadata } from 'next';
import type { Persona } from '@/lib/types';
import { fetchScan } from '@/lib/api';
import ScanWidget from '@/components/ScanWidget';
import ScoreCard from '@/components/ScoreCard';
import styles from '../../scan.module.css';

export async function generateMetadata(props: PageProps<'/scan/[postal]'>): Promise<Metadata> {
  const { postal } = await props.params;
  const { persona = 'solo' } = await props.searchParams ?? {};
  const result = await fetchScan(postal, String(persona) as Persona);
  if (!result) return { title: 'Havenly' };
  return {
    title: `${result.neighbourhood} · ${result.overall_score}/100 — Havenly`,
    description: result.verdict,
    openGraph: {
      title: `${result.neighbourhood} scores ${result.overall_score}/100 — Havenly`,
      description: result.verdict,
      url: `https://havenly.ca/${postal.replace(/\s/g, '')}?persona=${persona}`,
    },
  };
}

export default async function ScanResultPage(props: PageProps<'/scan/[postal]'>) {
  const { postal } = await props.params;
  const { persona = 'solo' } = await props.searchParams ?? {};
  const personaVal = String(persona) as Persona;

  const result = await fetchScan(postal, personaVal);

  return (
    <div className={styles.page}>
      <ScanWidget initialPostal={postal} initialPersona={personaVal} />
      {result ? (
        <>
          <ScoreCard result={result} />
          <div className={styles.footer}>Powered by open source data · Updated monthly</div>
        </>
      ) : (
        <div className={styles.emptyState}>
          <div className={styles.emptyIcon}>🔍</div>
          <div className={styles.emptyTitle}>No data for {postal}</div>
          <p className={styles.emptyDesc}>
            We don&apos;t have data for this postal code yet — it may be outside BC or not yet
            in our database. Try V6B 1A1 (Downtown Vancouver) or V5K 0A1 (East Vancouver).
          </p>
        </div>
      )}
    </div>
  );
}
