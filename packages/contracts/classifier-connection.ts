import { compatibleEndpoint } from './compatible-model.ts';

export const classifierPresets = {
  typesafe: {
    label: 'TypeSafe',
    models: ['jev-1.14.0', 'jev-1.16.0', 'jev-latest'],
    endpoint: 'https://api.typesafe.ai/v1/systemone',
  },
  vercel: {
    label: 'Vercel AI Gateway',
    models: ['typesafe-ai/jev', 'typesafe-ai/jev-1.14.0'],
    endpoint: 'https://ai-gateway.vercel.sh/typesafe/v1/systemone',
  },
  cloudflare: { label: 'Cloudflare Workers AI', models: ['typesafe/jev', 'typesafe/jev-1.14.0'] },
  openrouter: {
    label: 'OpenRouter',
    models: ['jev-latest'],
    endpoint: 'https://openrouter.ai/api/v1/systemone',
  },
  aimlapi: {
    label: 'AI/ML API',
    models: ['typesafe/jev', 'typesafe/jev-1.14', 'typesafe/jev-1.13'],
    endpoint: 'https://api.aimlapi.com/v1/decisions',
  },
  custom: { label: 'Custom', models: [] },
} as const;

export type ClassifierPreset = keyof typeof classifierPresets;
export type ClassifierConnection = { model: string } & (
  | { preset: Exclude<ClassifierPreset, 'cloudflare' | 'custom'> }
  | { preset: 'cloudflare'; accountId: string }
  | { preset: 'custom'; baseUrl: string; path?: string }
);

export const defaultClassifier = {
  preset: 'typesafe',
  model: classifierPresets.typesafe.models[0],
} as const;
export const systemOnePath = '/v1/systemone';
const accountIdPattern = /^[a-fA-F0-9]{32}$/;
const pathPattern = /^(?:\/(?!(?:\.{1,2})(?:\/|$))[a-zA-Z0-9._~-]+)+$/;

export function classifierEndpoint(connection: ClassifierConnection) {
  if (connection.preset === 'cloudflare') {
    if (!accountIdPattern.test(connection.accountId)) return;
    return `https://api.cloudflare.com/client/v4/accounts/${connection.accountId.toLowerCase()}/ai/run`;
  }
  if (connection.preset !== 'custom') return classifierPresets[connection.preset].endpoint;
  const endpoint = compatibleEndpoint(connection.baseUrl);
  const path = connection.path ?? systemOnePath;
  if (!endpoint || endpoint.insecure || !pathPattern.test(path)) return;
  return endpoint.baseUrl + path;
}
