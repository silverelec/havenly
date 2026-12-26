'use client';

import { useState, useEffect } from 'react';
import Image from 'next/image';
import { useRouter } from 'next/navigation';
import { PERSONAS, type Persona } from '@/lib/types';
import styles from './ScanWidget.module.css';

interface Props {
  initialPostal?: string;
  initialPersona?: Persona;
}

export default function ScanWidget({ initialPostal = '', initialPersona = 'solo' }: Props) {
  const router = useRouter();
  const [postal, setPostal] = useState(initialPostal);
  const [persona, setPersona] = useState<Persona>(initialPersona);
  const [error, setError] = useState('');

  useEffect(() => {
    setPostal(initialPostal);
    setPersona(initialPersona);
  }, [initialPostal, initialPersona]);

  function handleScan() {
    const clean = postal.replace(/[\s-]/g, '').toUpperCase();
    if (!/^V\d[A-Z]\d[A-Z]\d$/.test(clean)) {
      setError('Enter a full BC postal code, like V6B 1A1.');
      return;
    }
    setError('');
    router.push(`/scan/${clean}?persona=${persona}`);
  }

  function handleKey(e: React.KeyboardEvent) {
    if (e.key === 'Enter') handleScan();
  }

  return (
    <div className={styles.widget}>
      <div className={styles.label}>Enter a BC postal code</div>
      <div className={styles.inputRow}>
        <Image src="/icons/postal.png" alt="" width={30} height={30} className={`icon ${styles.inputIcon}`} />
        <input
          className={styles.input}
          type="text"
          placeholder="V6B 1A1"
          value={postal}
          onChange={e => { setPostal(e.target.value.toUpperCase()); setError(''); }}
          aria-label="BC postal code"
          aria-invalid={error !== ''}
          aria-describedby={error ? 'postal-error' : undefined}
          onKeyDown={handleKey}
          maxLength={7}
          autoComplete="off"
          spellCheck={false}
        />
        <button className={styles.btnScan} onClick={handleScan}>
          Scan →
        </button>
      </div>

      {error && (
        <p id="postal-error" role="alert" className={styles.error}>{error}</p>
      )}

      <div className={styles.divider}>
        <div className={styles.dividerLine} />
        <span className={styles.dividerText}>I am a…</span>
        <div className={styles.dividerLine} />
      </div>

      <div className={styles.personaRow}>
        {PERSONAS.map(p => (
          <button
            key={p.id}
            className={`${styles.personaCard} ${persona === p.id ? styles.personaCardActive : ''}`}
            onClick={() => setPersona(p.id)}
          >
            <Image
              src={p.icon}
              alt={p.name}
              width={52}
              height={52}
              className={persona === p.id ? '' : 'icon'}
            />
            <div className={styles.personaName}>{p.name}</div>
            <div className={styles.personaDesc}>{p.desc}</div>
          </button>
        ))}
      </div>
    </div>
  );
}
