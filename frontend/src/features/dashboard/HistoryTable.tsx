import { formatDate, formatLongMonth, formatMoney } from './format';

export function HistoryTable({ title, points, monthly = false }: {
  title: string;
  points: { date: string; value: number; interpolated?: boolean }[];
  monthly?: boolean;
}) {
  return (
    <details className="chart-history">
      <summary>{title}</summary>
      <div className="table-frame" tabIndex={0} role="region" aria-label={title}>
        <table className="flow-table">
          <caption className="sr-only">{title}, USD</caption>
          <thead><tr><th scope="col">{monthly ? 'Месяц' : 'Дата'}</th><th scope="col">Сумма</th></tr></thead>
          <tbody>
            {[...points].reverse().map((point) => (
              <tr key={point.date}>
                <th scope="row">
                  <time dateTime={point.date}>{monthly ? formatLongMonth(point.date) : formatDate(point.date)}</time>
                  {point.interpolated && <small> · интерполяция</small>}
                </th>
                <td>{formatMoney(point.value)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
