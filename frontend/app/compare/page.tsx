import Image from 'next/image';
import type { Metadata } from 'next';
import styles from './compare.module.css';

export const metadata: Metadata = {
  title: 'Compare Areas — Havenly',
  description: 'Compare two BC neighbourhoods side-by-side. Coming in v2.',
};

export default function ComparePage() {
  return (
    <div className={styles.page}>
      <div className={styles.hero}>
        <Image src="/icons/compare.png" alt="" width={72} height={72} className="icon" />
        <h1 className={styles.title}>Compare Areas</h1>
        <p className={styles.sub}>Coming in v2</p>
      </div>

      <div className={styles.card}>
        <h2 className={styles.cardTitle}>What&apos;s coming</h2>
        <ul className={styles.featureList}>
          <li>
            <span className={styles.featureDot} />
            Enter <strong>two BC postal codes</strong> and select a persona
          </li>
          <li>
            <span className={styles.featureDot} />
            <strong>Side-by-side breakdown</strong> across all 10 categories — winner highlighted per row
          </li>
          <li>
            <span className={styles.featureDot} />
            <strong>Overall winner verdict</strong> with plain-language summary
          </li>
          <li>
            <span className={styles.featureDot} />
            <strong>Shareable link</strong> → <code>havenly.ca/compare?a=V6B1A1&amp;b=V5K0A1&amp;persona=family</code>
          </li>
          <li>
            <span className={styles.featureDot} />
            Persona score comparison matrix — see which neighbourhood wins for each persona
          </li>
        </ul>
      </div>

      <div className={styles.cta}>
        <p className={styles.ctaText}>In the meantime, scan both postal codes individually:</p>
        <div className={styles.ctaLinks}>
          <a href="/" className={styles.ctaBtn}>
            <Image src="/icons/scan.png" alt="" width={18} height={18} className="icon" />
            Scan a neighbourhood
          </a>
        </div>
      </div>
    </div>
  );
}
