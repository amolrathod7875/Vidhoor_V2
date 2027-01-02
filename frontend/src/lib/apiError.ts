/** An error whose message is safe and useful to show to the user. */
export class ApiError extends Error {}

const SHOWN_STATUSES = new Set([401, 403, 409, 413, 422, 502, 503]);

export async function toApiError(response: Response, fallback: string): Promise<Error> {
  if (response.status === 401) return new ApiError("Your session has expired. Please sign in again.");
  if (SHOWN_STATUSES.has(response.status)) {
    const body = await response.json().catch(() => null);
    if (typeof body?.detail === "string") return new ApiError(body.detail);
  }
  return new Error(`${fallback} (${response.status})`);
}
