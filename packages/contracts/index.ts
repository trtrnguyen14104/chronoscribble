import { readFileSync } from 'node:fs';
import { Ajv2020 } from 'ajv/dist/2020.js';
import addFormats from 'ajv-formats';
export const readContract = (name: string) =>
  JSON.parse(readFileSync(new URL(name, import.meta.url), 'utf8'));
export const openapi = readContract('openapi.json');
export const defaults = readContract('defaults.json');
export const domain = readContract('domain.schema.json');
export const apiId = 'https://specs.example.invalid/ai-notebook/v2/openapi.json';
export const ajv = new Ajv2020({ strict: false, allErrors: true, validateFormats: true });
addFormats(ajv);
ajv.addSchema(domain);
ajv.addSchema(readContract('extraction.schema.json'));
ajv.addSchema({ $id: apiId, components: openapi.components });

const validators = new Map<string, ReturnType<typeof ajv.compile>>();
export function validate(schema: object, value: unknown): boolean {
  const key = JSON.stringify(schema);
  let validator = validators.get(key);
  if (!validator) {
    validator = ajv.compile({
      $id: new URL(`inline-${validators.size}.json`, apiId).href,
      components: openapi.components,
      ...schema,
    });
    validators.set(key, validator);
  }
  return validator(value) as boolean;
}

export class AppError extends Error {
  status: number;
  code: string;
  currentRevision?: number;
  constructor(status: number, code: string, message: string, currentRevision?: number) {
    super(message);
    this.status = status;
    this.code = code;
    this.currentRevision = currentRevision;
  }
}

export function requireValue(
  condition: unknown,
  status: number,
  code: string,
  message: string,
): asserts condition {
  if (!condition) throw new AppError(status, code, message);
}
