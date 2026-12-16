import { ApiError, asRecord, invalid } from "./parse";

export async function request(
  path: string,
  init?: RequestInit,
): Promise<unknown> {
  const response = await fetch(path, init);
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (!response.ok) {
    const failure = body === null ? null : asRecord(body, "error");
    throw new ApiError(
      response.status,
      failure === null ? "http_error" : String(failure.code ?? "http_error"),
      failure === null
        ? `the API answered ${response.status}`
        : String(failure.detail ?? "the API refused the request"),
    );
  }
  if (body === null) invalid("json");
  return body;
}
