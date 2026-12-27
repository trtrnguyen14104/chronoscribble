export const fold = (text: string) =>
  text.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '').replaceAll('đ', 'd').trim();
const topics: [string, RegExp][] = [
  ['code', /\b(thuat toan|lap trinh|programming|algorithms?)\b/],
  ['math-operations', /\b(toan|dai so|hinh hoc|math|mathematics|algebra|calculus|geometry)\b/],
  ['atom', /\b(vat ly|physics|quantum|nguyen tu)\b/],
  ['flask', /\b(hoa hoc|chemistry|thi nghiem|experiment)\b/],
  ['dna', /\b(sinh hoc|sinh vat|biology|genetics|di truyen|dna)\b/],
  ['plant', /\b(moi truong|environment|nature|thuc vat|plants?|eco|quang hop|photosynthesis)\b/],
  ['music-notes', /\b(am nhac|music|nhac|piano|guitar)\b/],
  ['paint-brush', /\b(art|design|thiet ke|nghe thuat|hoi hoa)\b/],
  ['book-open-text', /\b(van hoc|ngu van|literature|poetry|book|reading)\b/],
  ['translate', /\b(tieng anh|ngoai ngu|language|languages|english|grammar|vocabulary|ngu phap)\b/],
  ['bank', /\b(lich su|history|civilization|van minh)\b/],
  ['map-trifold', /\b(dia ly|geography|travel|du lich|ban do)\b/],
  ['scales', /\b(law|luat|justice|legal)\b/],
  ['chart-line-up', /\b(kinh te|tai chinh|economics|business|finance|marketing)\b/],
  ['stethoscope', /\b(y hoc|suc khoe|medicine|health|y te)\b/],
  ['brain', /\b(tam ly|psychology|neuroscience|ai|machine learning|hoc may|tri tue nhan tao)\b/],
  ['planet', /\b(astronomy|space|thien van|vu tru)\b/],
  ['barbell', /\b(sports?|the thao|fitness)\b/],
  ['cooking-pot', /\b(cooking|food|nau an|am thuc)\b/],
  ['database', /\b(database|databases|data|du lieu|sql)\b/],
  ['tree-structure', /\b(networks?|mang may tinh|mang|tcp|udp|dns|routing)\b/],
  ['globe', /\b(https?|web|internet)\b/],
  ['plugs-connected', /\b(websockets?|connection|ket noi)\b/],
  ['paper-plane-tilt', /\b(pub\/sub|publish|publisher|publishers)\b/],
  ['hard-drives', /\b(server|broker|may chu)\b/],
  ['hash', /\b(topics?|chu de)\b/],
  ['stack', /\b(qos|layers?)\b/],
  ['lock-key', /\b(security|bao mat|privacy)\b/],
  ['cpu', /\b(computers?|systems?|he dieu hanh|may tinh)\b/],
  ['code', /\b(code|software|phan mem)\b/],
];

export function makeResolver(catalog: Record<string, string>) {
  const brands = new Map<string, string>();
  for (const [id, label] of Object.entries(catalog))
    if (id.startsWith('s-')) {
      brands.set(fold(label), id);
      brands.set(id.slice(2), id);
    }
  // Prefer the full name. Only match unambiguous tech terms within longer labels.
  const aliases: Record<string, string> = {
    nodejs: 'nodedotjs',
    vue: 'vuedotjs',
    vuejs: 'vuedotjs',
    nextjs: 'nextdotjs',
    'react.js': 'react',
    reactjs: 'react',
    js: 'javascript',
    ts: 'typescript',
    'c++': 'cplusplus',
    'spring boot': 'springboot',
    k8s: 'kubernetes',
    golang: 'go',
    postgres: 'postgresql',
    html: 'html5',
    tailwind: 'tailwindcss',
    'c#': 'csharp',
  };
  const tech =
    /(?:^|[^\p{L}\p{N}])(react|vue(?:\.?js)?|node\.?js|c\+\+|c#|\.net|typescript|javascript|python|rust|kotlin|docker|kubernetes|k8s|git|github|linux|mongodb|postgres(?:ql)?|mqtt|graphql|nginx|redis|html5?|css|tailwind(?:css)?|flutter|tensorflow|android|firebase|mysql|next\.?js|angular|vite|golang|spring boot)(?![\p{L}\p{N}])/u;
  const ordinary = new Set([
    'music',
    'data',
    'history',
    'science',
    'art',
    'design',
    'health',
    'math',
    'book',
    'medium',
    'linear',
    'signal',
  ]);
  return (label: string, kind: string) => {
    const term = fold(label)
      .replace(/\.(pdf|md|markdown|txt)$/, '')
      .replace(/_/g, ' ');
    const direct = brands.get(term);
    if (
      direct &&
      !ordinary.has(term) &&
      (term.length >= 3 || ['c', 'r', 'go', 'c#'].includes(term))
    )
      return direct;
    const keyword = Object.hasOwn(aliases, term) ? term : term.match(tech)?.[1];
    if (keyword) {
      const brand = brands.get(aliases[keyword] ?? keyword);
      if (brand) return brand;
      if (keyword === 'c#') return 'p-code';
    }
    const category = topics.find(([, pattern]) => pattern.test(term));
    if (category) return 'p-' + category[0];
    const literal = 'p-' + term.replaceAll(' ', '-');
    if (Object.hasOwn(catalog, literal)) return literal;
    return kind === 'source'
      ? 'p-file-text'
      : kind === 'concept'
        ? 'p-lightbulb'
        : kind === 'notebook'
          ? 'p-book-open'
          : kind === 'ideaGroup'
            ? 'p-stack'
            : 'p-folder';
  };
}
