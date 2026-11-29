import { CircleAlert, LoaderCircle } from 'lucide-react';
import { Button } from '../components/ui/button';

export function Loading({ label }: { label: string }) {
  return <div className="status-panel" role="status"><LoaderCircle className="spinner" size={22} aria-hidden />{label}</div>;
}

export function ErrorPanel({ label, retry }: { label: string; retry: () => void }) {
  return (
    <div className="status-panel" role="alert">
      <CircleAlert size={22} aria-hidden />{label}
      <Button variant="outline" onClick={retry}>Повторить</Button>
    </div>
  );
}
