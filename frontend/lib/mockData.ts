import type { ScanResult, PickItem, Persona, ScoreColour } from './types';

function col(s: number): ScoreColour {
  return s >= 70 ? 'green' : s >= 40 ? 'amber' : 'red';
}

export const MOCK_SCANS: Record<string, Record<Persona, ScanResult>> = {
  'V6B1A1': {
    solo: {
      postal: 'V6B 1A1', fsa: 'V6B', neighbourhood: 'Downtown Vancouver',
      city: 'Vancouver', lat: 49.2827, lng: -123.1207, persona: 'solo',
      overall_score: 74,
      verdict: 'Outstanding for solo living. Exceptional transit and dining options make car-free life easy. Parks and green space are the main trade-off.',
      categories: [
        { id: 'transit',     name: 'Transit & Mobility',              icon: '/icons/transit.png',     score: 92, colour: col(92), annotation: 'SkyTrain station 200m away' },
        { id: 'groceries',   name: 'Groceries & Errands',             icon: '/icons/grocery.png',     score: 85, colour: col(85), annotation: '4 supermarkets within 800m' },
        { id: 'dining',      name: 'Dining & Cafes',                  icon: '/icons/dining.png',      score: 95, colour: col(95), annotation: '80+ restaurants nearby' },
        { id: 'nightlife',   name: 'Nightlife & Entertainment',       icon: '/icons/nightlife.png',   score: 88, colour: col(88), annotation: 'Dense bar & nightclub strip' },
        { id: 'schools',     name: 'Schools',                         icon: '/icons/transit.png',     score: 55, colour: col(55), annotation: '3 schools within 1.5km' },
        { id: 'childcare',   name: 'Childcare',                       icon: '/icons/family.png',      score: 40, colour: col(40), annotation: '2 daycares within 1km' },
        { id: 'health',      name: 'Health & Medical',                icon: '/icons/hospital.png',    score: 78, colour: col(78), annotation: 'St. Paul\'s Hospital 1.2km' },
        { id: 'recreation',  name: 'Recreation, Fitness & Libraries', icon: '/icons/recreation.png',  score: 72, colour: col(72), annotation: 'YMCA 400m away' },
        { id: 'parks',       name: 'Parks & Green Space',             icon: '/icons/park.png',        score: 48, colour: col(48), annotation: 'Robson Square 300m' },
        { id: 'safety',      name: 'Safety',                          icon: '/icons/safety.png',      score: 38, colour: col(38), annotation: 'Above-avg crime rate in FSA' },
      ],
      persona_scores: { family: 58, solo: 74, couple: 71, retiree: 55 },
    },
    family: {
      postal: 'V6B 1A1', fsa: 'V6B', neighbourhood: 'Downtown Vancouver',
      city: 'Vancouver', lat: 49.2827, lng: -123.1207, persona: 'family',
      overall_score: 58,
      verdict: 'Decent for families but limited childcare options and above-average crime reduce the score. Great transit and dining.',
      categories: [
        { id: 'transit',     name: 'Transit & Mobility',              icon: '/icons/transit.png',     score: 92, colour: col(92), annotation: 'SkyTrain station 200m away' },
        { id: 'groceries',   name: 'Groceries & Errands',             icon: '/icons/grocery.png',     score: 85, colour: col(85), annotation: '4 supermarkets within 800m' },
        { id: 'dining',      name: 'Dining & Cafes',                  icon: '/icons/dining.png',      score: 95, colour: col(95), annotation: '80+ restaurants nearby' },
        { id: 'nightlife',   name: 'Nightlife & Entertainment',       icon: '/icons/nightlife.png',   score: 88, colour: col(88), annotation: 'Dense bar & nightclub strip' },
        { id: 'schools',     name: 'Schools',                         icon: '/icons/transit.png',     score: 55, colour: col(55), annotation: '3 schools within 1.5km' },
        { id: 'childcare',   name: 'Childcare',                       icon: '/icons/family.png',      score: 40, colour: col(40), annotation: '2 daycares within 1km' },
        { id: 'health',      name: 'Health & Medical',                icon: '/icons/hospital.png',    score: 78, colour: col(78), annotation: 'St. Paul\'s Hospital 1.2km' },
        { id: 'recreation',  name: 'Recreation, Fitness & Libraries', icon: '/icons/recreation.png',  score: 72, colour: col(72), annotation: 'YMCA 400m away' },
        { id: 'parks',       name: 'Parks & Green Space',             icon: '/icons/park.png',        score: 48, colour: col(48), annotation: 'Robson Square 300m' },
        { id: 'safety',      name: 'Safety',                          icon: '/icons/safety.png',      score: 38, colour: col(38), annotation: 'Above-avg crime rate in FSA' },
      ],
      persona_scores: { family: 58, solo: 74, couple: 71, retiree: 55 },
    },
    couple: {
      postal: 'V6B 1A1', fsa: 'V6B', neighbourhood: 'Downtown Vancouver',
      city: 'Vancouver', lat: 49.2827, lng: -123.1207, persona: 'couple',
      overall_score: 71,
      verdict: 'A vibrant spot for couples. Excellent dining and nightlife balanced by solid transit. Safety and green space are weak points.',
      categories: [
        { id: 'transit',     name: 'Transit & Mobility',              icon: '/icons/transit.png',     score: 92, colour: col(92), annotation: 'SkyTrain station 200m away' },
        { id: 'groceries',   name: 'Groceries & Errands',             icon: '/icons/grocery.png',     score: 85, colour: col(85), annotation: '4 supermarkets within 800m' },
        { id: 'dining',      name: 'Dining & Cafes',                  icon: '/icons/dining.png',      score: 95, colour: col(95), annotation: '80+ restaurants nearby' },
        { id: 'nightlife',   name: 'Nightlife & Entertainment',       icon: '/icons/nightlife.png',   score: 88, colour: col(88), annotation: 'Dense bar & nightclub strip' },
        { id: 'schools',     name: 'Schools',                         icon: '/icons/transit.png',     score: 55, colour: col(55), annotation: '3 schools within 1.5km' },
        { id: 'childcare',   name: 'Childcare',                       icon: '/icons/family.png',      score: 40, colour: col(40), annotation: '2 daycares within 1km' },
        { id: 'health',      name: 'Health & Medical',                icon: '/icons/hospital.png',    score: 78, colour: col(78), annotation: 'St. Paul\'s Hospital 1.2km' },
        { id: 'recreation',  name: 'Recreation, Fitness & Libraries', icon: '/icons/recreation.png',  score: 72, colour: col(72), annotation: 'YMCA 400m away' },
        { id: 'parks',       name: 'Parks & Green Space',             icon: '/icons/park.png',        score: 48, colour: col(48), annotation: 'Robson Square 300m' },
        { id: 'safety',      name: 'Safety',                          icon: '/icons/safety.png',      score: 38, colour: col(38), annotation: 'Above-avg crime rate in FSA' },
      ],
      persona_scores: { family: 58, solo: 74, couple: 71, retiree: 55 },
    },
    retiree: {
      postal: 'V6B 1A1', fsa: 'V6B', neighbourhood: 'Downtown Vancouver',
      city: 'Vancouver', lat: 49.2827, lng: -123.1207, persona: 'retiree',
      overall_score: 55,
      verdict: 'Acceptable for retirees with excellent groceries and health access, but safety concerns and limited green space drag the score down.',
      categories: [
        { id: 'transit',     name: 'Transit & Mobility',              icon: '/icons/transit.png',     score: 92, colour: col(92), annotation: 'SkyTrain station 200m away' },
        { id: 'groceries',   name: 'Groceries & Errands',             icon: '/icons/grocery.png',     score: 85, colour: col(85), annotation: '4 supermarkets within 800m' },
        { id: 'dining',      name: 'Dining & Cafes',                  icon: '/icons/dining.png',      score: 95, colour: col(95), annotation: '80+ restaurants nearby' },
        { id: 'nightlife',   name: 'Nightlife & Entertainment',       icon: '/icons/nightlife.png',   score: 88, colour: col(88), annotation: 'Dense bar & nightclub strip' },
        { id: 'schools',     name: 'Schools',                         icon: '/icons/transit.png',     score: 55, colour: col(55), annotation: '3 schools within 1.5km' },
        { id: 'childcare',   name: 'Childcare',                       icon: '/icons/family.png',      score: 40, colour: col(40), annotation: '2 daycares within 1km' },
        { id: 'health',      name: 'Health & Medical',                icon: '/icons/hospital.png',    score: 78, colour: col(78), annotation: 'St. Paul\'s Hospital 1.2km' },
        { id: 'recreation',  name: 'Recreation, Fitness & Libraries', icon: '/icons/recreation.png',  score: 72, colour: col(72), annotation: 'YMCA 400m away' },
        { id: 'parks',       name: 'Parks & Green Space',             icon: '/icons/park.png',        score: 48, colour: col(48), annotation: 'Robson Square 300m' },
        { id: 'safety',      name: 'Safety',                          icon: '/icons/safety.png',      score: 38, colour: col(38), annotation: 'Above-avg crime rate in FSA' },
      ],
      persona_scores: { family: 58, solo: 74, couple: 71, retiree: 55 },
    },
  },
  'V5K0A1': {
    solo: {
      postal: 'V5K 0A1', fsa: 'V5K', neighbourhood: 'East Vancouver',
      city: 'Vancouver', lat: 49.2758, lng: -123.0422, persona: 'solo',
      overall_score: 66,
      verdict: 'A great blend of character and convenience. Strong transit connections and a thriving local dining scene make East Van a solid solo choice.',
      categories: [
        { id: 'transit',     name: 'Transit & Mobility',              icon: '/icons/transit.png',     score: 78, colour: col(78), annotation: 'Multiple bus routes, 10 min to SkyTrain' },
        { id: 'groceries',   name: 'Groceries & Errands',             icon: '/icons/grocery.png',     score: 72, colour: col(72), annotation: '3 grocers within 800m' },
        { id: 'dining',      name: 'Dining & Cafes',                  icon: '/icons/dining.png',      score: 80, colour: col(80), annotation: 'Eclectic dining on Commercial Dr' },
        { id: 'nightlife',   name: 'Nightlife & Entertainment',       icon: '/icons/nightlife.png',   score: 65, colour: col(65), annotation: 'Local bars & live music venues' },
        { id: 'schools',     name: 'Schools',                         icon: '/icons/transit.png',     score: 70, colour: col(70), annotation: '5 schools within 1.5km' },
        { id: 'childcare',   name: 'Childcare',                       icon: '/icons/family.png',      score: 58, colour: col(58), annotation: '4 daycares within 1km' },
        { id: 'health',      name: 'Health & Medical',                icon: '/icons/hospital.png',    score: 62, colour: col(62), annotation: 'Multiple clinics nearby' },
        { id: 'recreation',  name: 'Recreation, Fitness & Libraries', icon: '/icons/recreation.png',  score: 68, colour: col(68), annotation: 'Trout Lake community centre' },
        { id: 'parks',       name: 'Parks & Green Space',             icon: '/icons/park.png',        score: 75, colour: col(75), annotation: 'Trout Lake Park 0.8km' },
        { id: 'safety',      name: 'Safety',                          icon: '/icons/safety.png',      score: 60, colour: col(60), annotation: 'Average crime rate for Vancouver' },
      ],
      persona_scores: { family: 72, solo: 66, couple: 68, retiree: 65 },
    },
    family: {
      postal: 'V5K 0A1', fsa: 'V5K', neighbourhood: 'East Vancouver',
      city: 'Vancouver', lat: 49.2758, lng: -123.0422, persona: 'family',
      overall_score: 72,
      verdict: 'East Van is a family favourite for good reason — strong schools, parks, and community feel at a friendlier price point than the west side.',
      categories: [
        { id: 'transit',     name: 'Transit & Mobility',              icon: '/icons/transit.png',     score: 78, colour: col(78), annotation: 'Multiple bus routes, 10 min to SkyTrain' },
        { id: 'groceries',   name: 'Groceries & Errands',             icon: '/icons/grocery.png',     score: 72, colour: col(72), annotation: '3 grocers within 800m' },
        { id: 'dining',      name: 'Dining & Cafes',                  icon: '/icons/dining.png',      score: 80, colour: col(80), annotation: 'Eclectic dining on Commercial Dr' },
        { id: 'nightlife',   name: 'Nightlife & Entertainment',       icon: '/icons/nightlife.png',   score: 65, colour: col(65), annotation: 'Local bars & live music venues' },
        { id: 'schools',     name: 'Schools',                         icon: '/icons/transit.png',     score: 70, colour: col(70), annotation: '5 schools within 1.5km' },
        { id: 'childcare',   name: 'Childcare',                       icon: '/icons/family.png',      score: 58, colour: col(58), annotation: '4 daycares within 1km' },
        { id: 'health',      name: 'Health & Medical',                icon: '/icons/hospital.png',    score: 62, colour: col(62), annotation: 'Multiple clinics nearby' },
        { id: 'recreation',  name: 'Recreation, Fitness & Libraries', icon: '/icons/recreation.png',  score: 68, colour: col(68), annotation: 'Trout Lake community centre' },
        { id: 'parks',       name: 'Parks & Green Space',             icon: '/icons/park.png',        score: 75, colour: col(75), annotation: 'Trout Lake Park 0.8km' },
        { id: 'safety',      name: 'Safety',                          icon: '/icons/safety.png',      score: 60, colour: col(60), annotation: 'Average crime rate for Vancouver' },
      ],
      persona_scores: { family: 72, solo: 66, couple: 68, retiree: 65 },
    },
    couple: {
      postal: 'V5K 0A1', fsa: 'V5K', neighbourhood: 'East Vancouver',
      city: 'Vancouver', lat: 49.2758, lng: -123.0422, persona: 'couple',
      overall_score: 68,
      verdict: 'East Van\'s creative energy suits couples perfectly. Great local dining, parks, and a vibrant arts scene.',
      categories: [
        { id: 'transit',     name: 'Transit & Mobility',              icon: '/icons/transit.png',     score: 78, colour: col(78), annotation: 'Multiple bus routes, 10 min to SkyTrain' },
        { id: 'groceries',   name: 'Groceries & Errands',             icon: '/icons/grocery.png',     score: 72, colour: col(72), annotation: '3 grocers within 800m' },
        { id: 'dining',      name: 'Dining & Cafes',                  icon: '/icons/dining.png',      score: 80, colour: col(80), annotation: 'Eclectic dining on Commercial Dr' },
        { id: 'nightlife',   name: 'Nightlife & Entertainment',       icon: '/icons/nightlife.png',   score: 65, colour: col(65), annotation: 'Local bars & live music venues' },
        { id: 'schools',     name: 'Schools',                         icon: '/icons/transit.png',     score: 70, colour: col(70), annotation: '5 schools within 1.5km' },
        { id: 'childcare',   name: 'Childcare',                       icon: '/icons/family.png',      score: 58, colour: col(58), annotation: '4 daycares within 1km' },
        { id: 'health',      name: 'Health & Medical',                icon: '/icons/hospital.png',    score: 62, colour: col(62), annotation: 'Multiple clinics nearby' },
        { id: 'recreation',  name: 'Recreation, Fitness & Libraries', icon: '/icons/recreation.png',  score: 68, colour: col(68), annotation: 'Trout Lake community centre' },
        { id: 'parks',       name: 'Parks & Green Space',             icon: '/icons/park.png',        score: 75, colour: col(75), annotation: 'Trout Lake Park 0.8km' },
        { id: 'safety',      name: 'Safety',                          icon: '/icons/safety.png',      score: 60, colour: col(60), annotation: 'Average crime rate for Vancouver' },
      ],
      persona_scores: { family: 72, solo: 66, couple: 68, retiree: 65 },
    },
    retiree: {
      postal: 'V5K 0A1', fsa: 'V5K', neighbourhood: 'East Vancouver',
      city: 'Vancouver', lat: 49.2758, lng: -123.0422, persona: 'retiree',
      overall_score: 65,
      verdict: 'A comfortable neighbourhood for retirees with good transit, groceries, and proximity to parks. Health options are adequate.',
      categories: [
        { id: 'transit',     name: 'Transit & Mobility',              icon: '/icons/transit.png',     score: 78, colour: col(78), annotation: 'Multiple bus routes, 10 min to SkyTrain' },
        { id: 'groceries',   name: 'Groceries & Errands',             icon: '/icons/grocery.png',     score: 72, colour: col(72), annotation: '3 grocers within 800m' },
        { id: 'dining',      name: 'Dining & Cafes',                  icon: '/icons/dining.png',      score: 80, colour: col(80), annotation: 'Eclectic dining on Commercial Dr' },
        { id: 'nightlife',   name: 'Nightlife & Entertainment',       icon: '/icons/nightlife.png',   score: 65, colour: col(65), annotation: 'Local bars & live music venues' },
        { id: 'schools',     name: 'Schools',                         icon: '/icons/transit.png',     score: 70, colour: col(70), annotation: '5 schools within 1.5km' },
        { id: 'childcare',   name: 'Childcare',                       icon: '/icons/family.png',      score: 40, colour: col(40), annotation: '2 daycares within 1km' },
        { id: 'health',      name: 'Health & Medical',                icon: '/icons/hospital.png',    score: 62, colour: col(62), annotation: 'Multiple clinics nearby' },
        { id: 'recreation',  name: 'Recreation, Fitness & Libraries', icon: '/icons/recreation.png',  score: 68, colour: col(68), annotation: 'Trout Lake community centre' },
        { id: 'parks',       name: 'Parks & Green Space',             icon: '/icons/park.png',        score: 75, colour: col(75), annotation: 'Trout Lake Park 0.8km' },
        { id: 'safety',      name: 'Safety',                          icon: '/icons/safety.png',      score: 60, colour: col(60), annotation: 'Average crime rate for Vancouver' },
      ],
      persona_scores: { family: 72, solo: 66, couple: 68, retiree: 65 },
    },
  },
};

export const MOCK_PICKS: Record<string, Record<string, PickItem[]>> = {
  vancouver: {
    family: [
      { rank: 1, neighbourhood: 'Kitsilano',        postal_prefix: 'V6K', tags: ['🏖️ Beach access', '🏫 Top schools', '🛒 Great groceries'], persona_score: 84, overall_score: 81 },
      { rank: 2, neighbourhood: 'Mount Pleasant',   postal_prefix: 'V5T', tags: ['🚇 SkyTrain nearby', '🎨 Arts scene', '🏫 Good schools'],   persona_score: 79, overall_score: 76 },
      { rank: 3, neighbourhood: 'East Vancouver',   postal_prefix: 'V5K', tags: ['🌳 Trout Lake', '🏫 Strong schools', '🚌 Transit'],         persona_score: 72, overall_score: 70 },
      { rank: 4, neighbourhood: 'South Granville',  postal_prefix: 'V6H', tags: ['🛒 Urban Village', '🏫 French immersion', '🌳 Parks'],       persona_score: 68, overall_score: 67 },
      { rank: 5, neighbourhood: 'Marpole',          postal_prefix: 'V6P', tags: ['🚇 Canada Line', '🛒 Groceries', '🌿 Quiet streets'],       persona_score: 62, overall_score: 65 },
    ],
    solo: [
      { rank: 1, neighbourhood: 'Yaletown',         postal_prefix: 'V6B', tags: ['🚇 SkyTrain', '🍸 Nightlife', '🏃 Seawall'],              persona_score: 88, overall_score: 82 },
      { rank: 2, neighbourhood: 'Downtown Vancouver',postal_prefix: 'V6B', tags: ['🚇 SkyTrain', '🍜 Dining', '☕ Cafes'],                    persona_score: 74, overall_score: 72 },
      { rank: 3, neighbourhood: 'Gastown',          postal_prefix: 'V6A', tags: ['☕ Indie cafes', '🍸 Bars', '🎭 Arts'],                     persona_score: 71, overall_score: 68 },
      { rank: 4, neighbourhood: 'Commercial Drive',  postal_prefix: 'V5L', tags: ['🚇 SkyTrain', '🍕 Restaurants', '🎸 Live music'],          persona_score: 69, overall_score: 70 },
      { rank: 5, neighbourhood: 'Mount Pleasant',   postal_prefix: 'V5T', tags: ['☕ Café culture', '🎨 Creative hub', '🚲 Bikeable'],        persona_score: 65, overall_score: 66 },
    ],
    couple: [
      { rank: 1, neighbourhood: 'Kitsilano',        postal_prefix: 'V6K', tags: ['🏖️ Beaches', '🍽️ Dining', '🌳 Parks'],                   persona_score: 82, overall_score: 81 },
      { rank: 2, neighbourhood: 'Yaletown',         postal_prefix: 'V6B', tags: ['🚇 SkyTrain', '🍸 Nightlife', '🏃 Waterfront'],            persona_score: 78, overall_score: 75 },
      { rank: 3, neighbourhood: 'Mount Pleasant',   postal_prefix: 'V5T', tags: ['☕ Cafés', '🎨 Galleries', '🚲 Cycling'],                  persona_score: 74, overall_score: 72 },
      { rank: 4, neighbourhood: 'Strathcona',       postal_prefix: 'V6A', tags: ['🎸 Music scene', '🍺 Craft beer', '🌿 Community garden'], persona_score: 68, overall_score: 65 },
      { rank: 5, neighbourhood: 'False Creek South',postal_prefix: 'V5Z', tags: ['🌊 Waterfront', '🚴 Seawall', '🛒 Groceries'],             persona_score: 65, overall_score: 67 },
    ],
    retiree: [
      { rank: 1, neighbourhood: 'Kerrisdale',       postal_prefix: 'V6N', tags: ['🏥 Clinics', '🛒 Village shops', '🌳 Quiet parks'],         persona_score: 80, overall_score: 74 },
      { rank: 2, neighbourhood: 'Dunbar',           postal_prefix: 'V6S', tags: ['🌳 Parks', '🏥 Medical', '🛒 Groceries'],                   persona_score: 76, overall_score: 72 },
      { rank: 3, neighbourhood: 'South Granville',  postal_prefix: 'V6H', tags: ['🚌 Bus routes', '🏥 Health', '🛍️ Shopping'],               persona_score: 72, overall_score: 70 },
      { rank: 4, neighbourhood: 'Marpole',          postal_prefix: 'V6P', tags: ['🚇 Canada Line', '🛒 T&T Supermarket', '🌿 Quiet'],        persona_score: 68, overall_score: 67 },
      { rank: 5, neighbourhood: 'Oakridge',         postal_prefix: 'V5Z', tags: ['🚇 Canada Line', '🏥 VGH nearby', '🛒 Oakridge Centre'],   persona_score: 65, overall_score: 68 },
    ],
  },
};

export function getMockScan(postal: string, persona: string): ScanResult | null {
  const clean = postal.replace(/\s/g, '').toUpperCase();
  const scans = MOCK_SCANS[clean];
  if (!scans) return null;
  return scans[persona as Persona] ?? null;
}

export function getMockPicks(city: string, persona: string): PickItem[] {
  const cityKey = city.toLowerCase().replace(/\s/g, '-');
  const cityData = MOCK_PICKS[cityKey] ?? MOCK_PICKS['vancouver'];
  return cityData[persona as Persona] ?? cityData['family'] ?? [];
}
