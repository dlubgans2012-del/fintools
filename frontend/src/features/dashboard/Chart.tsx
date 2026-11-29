import { BarChart, LineChart, PieChart } from 'echarts/charts';
import { AriaComponent, GridComponent, TooltipComponent } from 'echarts/components';
import { init, use, type EChartsCoreOption, type EChartsType } from 'echarts/core';
import { CanvasRenderer } from 'echarts/renderers';
import { useEffect, useRef } from 'react';

use([AriaComponent, GridComponent, TooltipComponent, BarChart, LineChart, PieChart, CanvasRenderer]);

export function Chart({ name, option, className = '' }: {
  name: string;
  option: EChartsCoreOption;
  className?: string;
}) {
  const container = useRef<HTMLDivElement>(null);
  const chart = useRef<EChartsType | null>(null);

  useEffect(() => {
    const element = container.current;
    if (!element) return;
    const instance = init(element, null, { renderer: 'canvas' });
    const observer = new ResizeObserver(() => instance.resize());
    chart.current = instance;
    observer.observe(element);
    return () => {
      observer.disconnect();
      instance.dispose();
      chart.current = null;
    };
  }, []);

  useEffect(() => {
    chart.current?.setOption({
      animation: false,
      aria: { enabled: true, label: { description: name } },
      ...option,
    }, { notMerge: true });
  }, [option, name]);

  return <div ref={container} className={`chart ${className}`} role="img" aria-label={name} />;
}
