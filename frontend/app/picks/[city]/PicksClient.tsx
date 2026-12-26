'use client';

import Image from 'next/image';
import { useRouter } from 'next/navigation';
import type { Persona, PickItem, PersonaMeta } from '@/lib/types';
import styles from './picks.module.css';

const RANK_STYLE: Record<number, { label: string; bg: string; color: string }> = {
  1: { label: '#1', bg: '#FFD700', color: '#7a5600' },
  2: { label: '#2', bg: '#C0C0C0', color: '#4a4a4a' },
  3: { label: '#3', bg: '#CD7F32', color: '#fff' },
};

interface Props {
  city: string;
  persona: Persona;
  picks: PickItem[];
  cities: string[];
  personas: PersonaMeta[];
}

export default function PicksClient({ city, persona, picks, cities, personas }: Props) {
  const router = useRouter();

  function navigate(newCity?: string, newPersona?: string) {
    const c = (newCity ?? city).toLowerCase().replace(/\s/g, '-');
    const p = newPersona ?? persona;
    router.push(`/picks/${c}?persona=${p}`);
  }

  const displayCity = city.charAt(0).toUpperCase() + city.slice(1).replace(/-/g, ' ');
  const displayPersona = persona.charAt(0).toUpperCase() + persona.slice(1);

  function scoreColour(s: number) {
    if (s >= 70) return styles.scoreGreen;
    if (s >= 40) return styles.scoreAmber;
    return styles.scoreRed;
  }

  return (
    <div className={styles.page}>
      {/* Filter bar */}
      <div className={styles.filterCard}>
        <div className={styles.filterSection}>
          <label className={styles.filterLabel}>City</label>
          <select
            className={styles.select}
            value={city}
            onChange={e => navigate(e.target.value, persona)}
          >
            {cities.map(c => (
              <option key={c} value={c.toLowerCase().replace(/\s/g, '-')}>{c}</option>
            ))}
          </select>
        </div>

        <div className={styles.filterDivider} />

        <div className={styles.filterSection}>
          <label className={styles.filterLabel}>Persona</label>
          <div className={styles.personaSelector}>
            {personas.map(p => (
              <button
                key={p.id}
                className={`${styles.personaChip} ${persona === p.id ? styles.personaChipActive : ''}`}
                onClick={() => navigate(city, p.id)}
              >
                <Image src={p.icon} alt={p.name} width={18} height={18} className={persona === p.id ? '' : 'icon'} />
                {p.name}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Results label */}
      <div className={styles.resultsLabel}>
        Top {picks.length} for <strong>{displayPersona}</strong> · {displayCity}
      </div>

      {/* Pick cards */}
      <div className={styles.pickList}>
        {picks.map(item => {
          const rank = RANK_STYLE[item.rank] ?? { label: `#${item.rank}`, bg: 'var(--border)', color: 'var(--text-muted)' };
          return (
            <div key={item.rank} className={styles.pickCard}>
              <div
                className={styles.rankBadge}
                style={{ background: rank.bg, color: rank.color }}
              >
                {rank.label}
              </div>

              <div className={styles.pickMain}>
                <div className={styles.pickName}>{item.neighbourhood}</div>
                <div className={styles.pickPostal}>{item.postal_prefix} · {displayCity}</div>
                <div className={styles.tagRow}>
                  {item.tags.map(tag => (
                    <span key={tag} className={styles.tag}>{tag}</span>
                  ))}
                </div>
              </div>

              <div className={styles.pickScores}>
                <div className={styles.personaScore}>
                  <Image src={personas.find(p => p.id === persona)?.icon ?? ''} alt="" width={20} height={20} className="icon" />
                  <span className={`${styles.personaScoreNum} ${scoreColour(item.persona_score)}`}>
                    {item.persona_score}
                  </span>
                </div>
                <RingMini score={item.overall_score} />
              </div>
            </div>
          );
        })}
      </div>

      <div className={styles.footer}>Powered by open source data · Updated monthly</div>
    </div>
  );
}

function RingMini({ score }: { score: number }) {
  const r = 22;
  const circ = 2 * Math.PI * r;
  const offset = circ - (score / 100) * circ;
  const colour = score >= 70 ? '#6366f1' : score >= 40 ? '#f59e0b' : '#ef4444';

  return (
    <div className={styles.ringMini}>
      <svg width={52} height={52} viewBox="0 0 52 52">
        <circle cx={26} cy={26} r={r} fill="none" stroke="var(--border)" strokeWidth={5} />
        <circle
          cx={26} cy={26} r={r}
          fill="none" stroke={colour} strokeWidth={5}
          strokeLinecap="round"
          strokeDasharray={circ}
          strokeDashoffset={offset}
          transform="rotate(-90 26 26)"
        />
      </svg>
      <div className={styles.ringMiniScore} style={{ color: colour }}>{score}</div>
    </div>
  );
}
