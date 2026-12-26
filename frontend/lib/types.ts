export type Persona = 'family' | 'solo' | 'couple' | 'retiree';
export type ScoreColour = 'green' | 'amber' | 'red';

export interface CategoryScore {
  id: string;
  name: string;
  icon: string;
  score: number;
  colour: ScoreColour;
  annotation: string;
}

export interface ScanResult {
  postal: string;
  fsa: string;
  neighbourhood: string;
  city: string;
  lat: number;
  lng: number;
  persona: Persona;
  overall_score: number;
  verdict: string;
  categories: CategoryScore[];
  persona_scores: Record<Persona, number>;
}

export interface PickItem {
  rank: number;
  neighbourhood: string;
  postal_prefix: string;
  tags: string[];
  persona_score: number;
  overall_score: number;
}

export interface PersonaMeta {
  id: Persona;
  name: string;
  desc: string;
  icon: string;
}

export const PERSONAS: PersonaMeta[] = [
  { id: 'family',  name: 'Family',  desc: 'Schools & childcare',  icon: '/icons/family.png'  },
  { id: 'solo',    name: 'Solo',    desc: 'Transit & dining',     icon: '/icons/solo.png'    },
  { id: 'couple',  name: 'Couple',  desc: 'Nightlife & parks',    icon: '/icons/couple.png'  },
  { id: 'retiree', name: 'Retiree', desc: 'Health & groceries',   icon: '/icons/retiree.png' },
];

export const CITIES = [
  'Vancouver', 'Richmond', 'Burnaby', 'Surrey',
  'North Vancouver', 'Coquitlam', 'New Westminster',
  'Langley', 'Delta', 'Abbotsford',
];

export function scoreColour(score: number): ScoreColour {
  if (score >= 70) return 'green';
  if (score >= 40) return 'amber';
  return 'red';
}
