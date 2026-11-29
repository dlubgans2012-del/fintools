export class ApiError extends Error {
  constructor(status: number, readonly code?: string) {
    super(`API: ${status}`);
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api/v1${path}`, { ...init, cache: 'no-store' });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(response.status, typeof body?.error === 'string' ? body.error : undefined);
  }
  return response.json() as Promise<T>;
}
