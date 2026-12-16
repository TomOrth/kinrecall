/**
 * Boundary parsers shared by the workbench and evaluation API modules.
 *
 * Every response is parsed into a typed value, so a body the app cannot
 * understand becomes one error instead of a half-rendered pane.
 */

/** One refusal or failure from the API, with the code the server named. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

export function invalid(what: string): never {
  throw new ApiError(0, "invalid_response", `invalid ${what} response`);
}

export function asRecord(
  value: unknown,
  what: string,
): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    invalid(what);
  }
  return value as Record<string, unknown>;
}

export function asString(
  source: Record<string, unknown>,
  key: string,
  what: string,
) {
  const value = source[key];
  if (typeof value !== "string") invalid(what);
  return value;
}

export function asNullableString(
  source: Record<string, unknown>,
  key: string,
  what: string,
) {
  const value = source[key];
  if (value === null || value === undefined) return null;
  if (typeof value !== "string") invalid(what);
  return value;
}

export function asArray<T>(
  value: unknown,
  what: string,
  parse: (item: unknown, what: string) => T,
): T[] {
  if (!Array.isArray(value)) invalid(what);
  return value.map((item) => parse(item, what));
}

export function asStringArray(value: unknown, what: string): string[] {
  if (!Array.isArray(value) || value.some((item) => typeof item !== "string")) {
    invalid(what);
  }
  return value as string[];
}

export function asOneOf<T extends string>(
  value: unknown,
  allowed: readonly T[],
  what: string,
): T {
  if (typeof value !== "string" || !allowed.includes(value as T)) invalid(what);
  return value as T;
}

export function asNumber(
  source: Record<string, unknown>,
  key: string,
  what: string,
) {
  const value = source[key];
  if (typeof value !== "number") invalid(what);
  return value;
}

export function asNullableNumber(
  source: Record<string, unknown>,
  key: string,
  what: string,
) {
  const value = source[key];
  if (value === null || value === undefined) return null;
  if (typeof value !== "number") invalid(what);
  return value;
}

export function asBoolean(
  source: Record<string, unknown>,
  key: string,
  what: string,
) {
  const value = source[key];
  if (typeof value !== "boolean") invalid(what);
  return value;
}
