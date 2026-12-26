'use client';

import Image from 'next/image';
import { useState } from 'react';
import type { ScanResult, Persona } from '@/lib/types';
import { PERSONAS } from '@/lib/types';
import styles from './ScoreCard.module.css';

interface Props {
  result: ScanResult;
}

export default function ScoreCard({ result }: Props) {
  const [copied, setCopied] = useState(false);

  const topStats = [
    { label: 'Overall Score',  icon: '/icons/overall.png',  value: result.overall_score,           colour: result.overall_score >= 70 ? 'green' : result.overall_score >= 40 ? 'amber' : 'red' },
    { label: 'Transit',        icon: '/icons/transit.png',  value: result.categories.find(c => c.id === 'transit')?.score   ?? 0, colour: result.categories.find(c => c.id === 'transit')?.colour   ?? 'amber' },
    { label: 'Safety',         icon: '/icons/safety.png',   value: result.categories.find(c => c.id === 'safety')?.score    ?? 0, colour: result.categories.find(c => c.id === 'safety')?.colour    ?? 'amber' },
    { label: 'Dining & Cafes', icon: '/icons/dining.png',   value: result.categories.find(c => c.id === 'dining')?.score    ?? 0, colour: result.categories.find(c => c.id === 'dining')?.colour    ?? 'amber' },
  ];

  function colourClass(colour: string) {
    if (colour === 'green') return styles.scoreGreen;
    if (colour === 'red')   return styles.scoreRed;
    return styles.scoreAmber;
  }

  function badgeClass(colour: string) {
    if (colour === 'green') return 'badge-green';
    if (colour === 'red')   return 'badge-red';
    return 'badge-amber';
  }

  function copyLink() {
    const url = `${window.location.origin}/scan/${result.postal.replace(/\s/g, '')}?persona=${result.persona}`;
    navigator.clipboard.writeText(url).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  }

  return (
    <>
      {/* Stat cards row */}
      <div className={styles.statCards}>
        {topStats.map(s => (
          <div key={s.label} className={styles.statCard}>
            <div className={styles.statLabel}>
              {s.label}
              <Image src={s.icon} alt="" width={20} height={20} className="icon" />
            </div>
            <div className={`${styles.statValue} ${colourClass(s.colour)}`}>{s.value}</div>
            <span className={`${styles.badge} ${badgeClass(s.colour)}`}>
              {s.colour === 'green' ? 'Great' : s.colour === 'amber' ? 'Average' : 'Needs work'}
            </span>
          </div>
        ))}
      </div>

      {/* Bottom two-column grid */}
      <div className={styles.bottomGrid}>
        {/* Left: Category Breakdown */}
        <div className={styles.card}>
          <div className={styles.cardTitle}>Category Breakdown</div>
          <div className={styles.cardSub}>All 10 categories · {result.persona.charAt(0).toUpperCase() + result.persona.slice(1)} persona</div>
          <div className={styles.scoreTable}>
            {result.categories.map(cat => (
              <div key={cat.id} className={styles.scoreRow}>
                <Image src={cat.icon} alt="" width={22} height={22} className="icon" style={{ flexShrink: 0 }} />
                <div className={styles.catName}>{cat.name}</div>
                <div className={styles.barWrap}>
                  <div
                    className={`${styles.bar} ${colourClass(cat.colour)}`}
                    style={{ width: `${cat.score}%` }}
                  />
                </div>
                <div className={`${styles.scoreNum} ${colourClass(cat.colour)}`}>{cat.score}</div>
                <div className={styles.annotation}>{cat.annotation}</div>
              </div>
            ))}
          </div>
        </div>

        {/* Right: Hero panel */}
        <div className={styles.card}>
          {/* Ring chart */}
          <div className={styles.ringWrap}>
            <RingChart score={result.overall_score} />
          </div>

          <div className={styles.heroNeighbourhood}>{result.neighbourhood}</div>
          <div className={styles.heroPostal}>{result.postal} · {result.city}</div>

          <p className={styles.verdict}>{result.verdict}</p>

          <div className={styles.personaScoresTitle}>Score by Persona</div>
          <div className={styles.personaScores}>
            {PERSONAS.map(p => {
              const score = result.persona_scores[p.id];
              const isActive = p.id === result.persona;
              const pColour = score >= 70 ? 'green' : score >= 40 ? 'amber' : 'red';
              return (
                <div key={p.id} className={`${styles.personaScoreRow} ${isActive ? styles.personaScoreRowActive : ''}`}>
                  <Image src={p.icon} alt={p.name} width={20} height={20} className={isActive ? '' : 'icon'} />
                  <span className={styles.personaScoreName}>{p.name}</span>
                  <div className={styles.personaBarWrap}>
                    <div
                      className={`${styles.personaBar} ${colourClass(pColour)}`}
                      style={{ width: `${score}%` }}
                    />
                  </div>
                  <span className={`${styles.personaScoreNum} ${colourClass(pColour)}`}>{score}</span>
                </div>
              );
            })}
          </div>

          <button className={styles.shareBtn} onClick={copyLink}>
            {copied ? '✓ Link copied!' : '🔗 Copy shareable link'}
          </button>
        </div>
      </div>
    </>
  );
}

function RingChart({ score }: { score: number }) {
  const radius = 52;
  const stroke = 10;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference - (score / 100) * circumference;

  const colour = score >= 70 ? '#6366f1' : score >= 40 ? '#f59e0b' : '#ef4444';

  return (
    <div className={styles.ring}>
      <svg width={130} height={130} viewBox="0 0 130 130">
        {/* Track */}
        <circle
          cx={65} cy={65} r={radius}
          fill="none"
          stroke="var(--border)"
          strokeWidth={stroke}
        />
        {/* Progress */}
        <circle
          cx={65} cy={65} r={radius}
          fill="none"
          stroke={colour}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={offset}
          transform="rotate(-90 65 65)"
          style={{ transition: 'stroke-dashoffset 0.8s ease' }}
        />
      </svg>
      <div className={styles.ringScore} style={{ color: colour }}>{score}</div>
      <div className={styles.ringLabel}>/ 100</div>
    </div>
  );
}
