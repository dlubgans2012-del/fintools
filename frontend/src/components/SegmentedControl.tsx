import { Button } from './ui/button';

export function SegmentedControl<T extends string>({ label, items, value, onChange, disabled }: {
  label: string;
  items: readonly { value: T; label: string; accessibleLabel?: string }[];
  value: T;
  onChange: (value: T) => void;
  disabled?: boolean;
}) {
  return (
    <div className="segmented" role="group" aria-label={label}>
      {items.map((item) => (
        <Button
          key={item.value}
          type="button"
          size="sm"
          variant="ghost"
          aria-label={item.accessibleLabel}
          aria-pressed={item.value === value}
          aria-disabled={disabled || undefined}
          onClick={() => { if (!disabled && item.value !== value) onChange(item.value); }}
        >
          {item.label}
        </Button>
      ))}
    </div>
  );
}
