import ScanWidget from '@/components/ScanWidget';
import styles from './scan.module.css';

export default function HomePage() {
  return (
    <div className={styles.page}>
      <ScanWidget />
      <div className={styles.emptyState}>
        <div className={styles.emptyIcon}>🏘️</div>
        <div className={styles.emptyTitle}>Enter a postal code to get started</div>
        <p className={styles.emptyDesc}>
          Type any BC postal code above and select your lifestyle persona.
          We&apos;ll score the neighbourhood across 10 categories — instantly.
        </p>
        <div className={styles.exampleLinks}>
          <span className={styles.exampleLabel}>Try an example:</span>
          <a href="/scan/V6B1A1?persona=solo" className={styles.exampleLink}>Downtown Vancouver</a>
          <a href="/scan/V5K0A1?persona=family" className={styles.exampleLink}>East Vancouver</a>
        </div>
      </div>
      <div className={styles.footer}>Powered by open source data · Updated monthly</div>
    </div>
  );
}
