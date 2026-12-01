import { useRef, useState } from 'react';
import { errorMessage } from './ledger';

export function useSubmission() {
  const pending = useRef(false);
  const attempt = useRef<{ fingerprint: string; key: string } | undefined>(undefined);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit<T>(fingerprint: string, perform: (key: string) => Promise<T>, done: (value: T) => void) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError('');
    if (attempt.current?.fingerprint !== fingerprint) {
      attempt.current = { fingerprint, key: crypto.randomUUID() };
    }
    try {
      const result = await perform(attempt.current.key);
      attempt.current = undefined;
      done(result);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  return { busy, error, setError, submit };
}
