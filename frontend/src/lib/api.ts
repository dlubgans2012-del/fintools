export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api/v1${path}`, { ...init, cache: 'no-store' });
  if (!response.ok) throw new Error(`API: ${response.status}`);
  return response.json() as Promise<T>;
}
