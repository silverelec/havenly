import Image from 'next/image';
import type { Metadata } from 'next';
import styles from './about.module.css';

export const metadata: Metadata = {
  title: 'About — Havenly',
  description: 'How Havenly scores BC neighbourhoods across 10 categories.',
};

const HOW_IT_WORKS = [
  {
    step: '1',
    title: 'Enter your postal code',
    desc: 'Type any BC postal code. Havenly looks up its precise geographic centroid to anchor all nearby searches.',
  },
  {
    step: '2',
    title: 'Choose your persona',
    desc: 'Select Family, Solo, Couple, or Retiree. Each persona applies a different weight profile to the 10 scoring categories.',
  },
  {
    step: '3',
    title: 'Get your score',
    desc: 'Havenly runs spatial queries against our pre-loaded database — counting POIs within set radii — and computes a weighted livability score. Results in ~200ms.',
  },
  {
    step: '4',
    title: 'Share or compare',
    desc: 'Copy a shareable link for any result. Comparison mode (coming in v2) lets you place two neighbourhoods side-by-side.',
  },
];

const DATA_SOURCES = [
  {
    icon: '/icons/transit.png',
    name: 'OpenStreetMap',
    desc: 'Points of interest: cafes, restaurants, parks, schools, hospitals, gyms, libraries, daycares — refreshed monthly via the Overpass API.',
    badge: 'Open data',
  },
  {
    icon: '/icons/transit.png',
    name: 'TransLink & BC Transit (GTFS)',
    desc: 'Bus stops, SkyTrain stations, and West Coast Express locations with route type metadata. Sourced from official GTFS feeds.',
    badge: 'Open data',
  },
  {
    icon: '/icons/safety.png',
    name: 'Statistics Canada',
    desc: 'Crime incident rates by Forward Sortation Area (FSA). Used to compute the Safety score — lower crime = higher score.',
    badge: 'Open data',
  },
  {
    icon: '/icons/postal.png',
    name: 'Canada Post FSA data',
    desc: 'Postal code to latitude/longitude centroid lookup table — the anchor for all spatial radius queries.',
    badge: 'Open data',
  },
];

const CATEGORIES = [
  { icon: '/icons/transit.png',     name: 'Transit & Mobility',              radius: '500m' },
  { icon: '/icons/grocery.png',     name: 'Groceries & Errands',             radius: '800m' },
  { icon: '/icons/dining.png',      name: 'Dining & Cafes',                  radius: '500m' },
  { icon: '/icons/nightlife.png',   name: 'Nightlife & Entertainment',       radius: '500m' },
  { icon: '/icons/transit.png',     name: 'Schools',                         radius: '1.5km' },
  { icon: '/icons/family.png',      name: 'Childcare',                       radius: '1km' },
  { icon: '/icons/hospital.png',    name: 'Health & Medical',                radius: '2km' },
  { icon: '/icons/recreation.png',  name: 'Recreation, Fitness & Libraries', radius: '1km' },
  { icon: '/icons/park.png',        name: 'Parks & Green Space',             radius: '1km' },
  { icon: '/icons/safety.png',      name: 'Safety',                          radius: 'FSA' },
];

export default function AboutPage() {
  return (
    <div className={styles.page}>
      {/* How it works */}
      <section className={styles.section}>
        <h2 className={styles.sectionTitle}>How it works</h2>
        <div className={styles.stepsGrid}>
          {HOW_IT_WORKS.map(item => (
            <div key={item.step} className={styles.stepCard}>
              <div className={styles.stepNum}>{item.step}</div>
              <div className={styles.stepTitle}>{item.title}</div>
              <p className={styles.stepDesc}>{item.desc}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Scoring formula */}
      <section className={styles.section}>
        <h2 className={styles.sectionTitle}>Scoring formula</h2>
        <div className={styles.card}>
          <p className={styles.cardText}>
            Each category is scored 0–100 from what is within a set radius of the postal code centroid. For shops and services, closer places count for more. For transit, rail and SkyTrain stops count three times as much as bus stops. That count then goes on a curve, so the first few places matter most:
          </p>
          <div className={styles.formula}>
            <code>score = min(70 × ln(count + 1) / ln(expected + 1), 100)</code>
          </div>
          <p className={styles.cardText}>
            The <strong>expected count</strong> is a baseline per category: reaching it scores 70 (for example, 3 for Groceries or 20 for Dining). Safety is the exception and comes from violent and property crime rates for the postal area.
            The <strong>overall score</strong> is a weighted average of all 10 category scores, using your selected persona&apos;s weight profile.
          </p>

          <div className={styles.catTable}>
            <div className={styles.catTableHeader}>
              <span>Category</span>
              <span>Search radius</span>
            </div>
            {CATEGORIES.map(cat => (
              <div key={cat.name} className={styles.catTableRow}>
                <div className={styles.catTableName}>
                  <Image src={cat.icon} alt="" width={18} height={18} className="icon" />
                  {cat.name}
                </div>
                <span className={styles.radiusBadge}>{cat.radius}</span>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Data sources */}
      <section className={styles.section}>
        <h2 className={styles.sectionTitle}>Data sources</h2>
        <div className={styles.sourcesGrid}>
          {DATA_SOURCES.map(src => (
            <div key={src.name} className={styles.sourceCard}>
              <div className={styles.sourceHeader}>
                <Image src={src.icon} alt="" width={24} height={24} className="icon" />
                <div>
                  <div className={styles.sourceName}>{src.name}</div>
                  <span className={styles.sourceBadge}>{src.badge}</span>
                </div>
              </div>
              <p className={styles.sourceDesc}>{src.desc}</p>
            </div>
          ))}
        </div>
      </section>

      <div className={styles.footer}>
        Powered by open source data · All sources publicly available and free
      </div>
    </div>
  );
}
