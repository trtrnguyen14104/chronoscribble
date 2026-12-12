import defaults from './defaults.json' with { type: 'json' };

export const { compatiblePresets } = defaults.modelConnection;
export const modelProfiles = {
  ...defaults.modelConnection.nativeProviders,
  ...compatiblePresets,
};

export type ModelMetadata = {
  label: string;
  context?: number;
  vision?: boolean;
  tools?: boolean;
};

export type CompatiblePreset = keyof typeof compatiblePresets;
export type SchemaSupport = 'supported' | 'unsupported' | 'unknown';
export const nativeProviders = ['openai', 'anthropic', 'gemini'] as const;
export type ModelProvider = (typeof nativeProviders)[number] | 'openai_compatible';
export const modelSettingsPath = '/settings/model';
export const compatibleModelIdPattern = /^[^\s\x00-\x1f\x7f]*$/u;
export const compatibleModelIdLimit = 256;
export const timeoutSeconds = { minimum: 1, maximum: 600, standard: 90, coldStart: 180 };

export function compatibleEndpoint(value: string) {
  if (!/^https?:\/\//i.test(value.trim()) || value.includes('\\') || /[\x00-\x1f\x7f]/.test(value))
    return;
  let url: URL;
  try {
    url = new URL(value.trim());
  } catch {
    return;
  }
  if (
    !['http:', 'https:'].includes(url.protocol) ||
    url.username ||
    url.password ||
    url.search ||
    url.hash ||
    /[?#]/.test(value) ||
    /^https?:\/\/[^/]*@/i.test(value.trim())
  )
    return;
  const loopback = ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname);
  const baseUrl = url.origin + url.pathname.replace(/\/+$/, '');
  if (baseUrl.length > 2048) return;
  return {
    baseUrl,
    loopback,
    insecure: url.protocol === 'http:' && !loopback,
  };
}
